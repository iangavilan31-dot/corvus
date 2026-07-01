"""
CORVUS System Monitor — real machine awareness.

Samples CPU/RAM/disk/GPU every 15s.
psutil.cpu_percent(interval=None) used — non-blocking after priming.
PowerShell thermal polling removed — too expensive for a 10s loop.
"""
import asyncio
import subprocess
import time
from dataclasses import dataclass, field
from typing import Optional, Callable

try:
    import psutil
    _PSUTIL = True
    # Prime the CPU counter so interval=None works from the first call
    psutil.cpu_percent(interval=None)
except ImportError:
    _PSUTIL = False


@dataclass
class SystemSnapshot:
    cpu_percent:        float = 0.0
    ram_percent:        float = 0.0
    ram_available_gb:   float = 0.0
    disk_percent:       float = 0.0
    disk_free_gb:       float = 0.0
    gpu_percent:        float = 0.0
    gpu_memory_percent: float = 0.0
    gpu_memory_used_gb: float = 0.0
    gpu_temp_c:         float = 0.0
    gpu_name:           str   = ''
    network_up_mbps:    float = 0.0
    network_down_mbps:  float = 0.0
    battery_percent:    Optional[float] = None
    battery_plugged:    bool  = True
    thermal_throttling: bool  = False
    timestamp:          float = field(default_factory=time.time)

    @property
    def is_under_pressure(self) -> bool:
        return self.cpu_percent > 85 or self.ram_percent > 85 or self.gpu_memory_percent > 90

    @property
    def is_low_battery(self) -> bool:
        return (self.battery_percent is not None
                and self.battery_percent < 20
                and not self.battery_plugged)

    def summary(self) -> str:
        parts = [
            f"CPU {self.cpu_percent:.0f}%",
            f"RAM {self.ram_percent:.0f}% ({self.ram_available_gb:.1f}GB free)",
        ]
        if self.gpu_name:
            parts.append(f"GPU {self.gpu_percent:.0f}% mem {self.gpu_memory_percent:.0f}%")
            if self.gpu_temp_c > 0:
                parts.append(f"temp {self.gpu_temp_c:.0f}°C")
        if self.battery_percent is not None:
            plug = "charging" if self.battery_plugged else "battery"
            parts.append(f"{plug} {self.battery_percent:.0f}%")
        return " | ".join(parts)


class SystemMonitor:
    SAMPLE_INTERVAL = 15.0  # seconds between samples (up from 10)

    def __init__(self):
        self._snapshot  = SystemSnapshot()
        self._running   = False
        self._prev_net_bytes: Optional[tuple] = None
        self._prev_net_time:  float = 0
        self._on_update:  Optional[Callable] = None
        self._on_alert:   Optional[Callable] = None
        self._alerted:    set[str] = set()
        # nvidia-smi available flag — checked once
        self._nvidia_available: Optional[bool] = None
        # AMD / Windows perf counter fallback
        self._amd_available: Optional[bool] = None
        self._amd_gpu_name:  str = ''
        self._amd_vram_total_bytes: float = 0.0

    @property
    def snapshot(self) -> SystemSnapshot:
        return self._snapshot

    @property
    def available(self) -> bool:
        return _PSUTIL

    def set_callbacks(self, on_update: Callable, on_alert: Callable):
        self._on_update = on_update
        self._on_alert  = on_alert

    async def run(self):
        self._running = True
        while self._running:
            try:
                self._snapshot = await asyncio.get_event_loop().run_in_executor(
                    None, self._collect
                )
                await self._check_alerts()
                if self._on_update:
                    await self._on_update(self._snapshot)
            except Exception as e:
                print(f"[SystemMonitor] Error: {e}")
            await asyncio.sleep(self.SAMPLE_INTERVAL)

    def stop(self):
        self._running = False

    def _collect(self) -> SystemSnapshot:
        snap = SystemSnapshot()
        if not _PSUTIL:
            return snap

        # Non-blocking — returns delta since last call (primed at import)
        snap.cpu_percent = psutil.cpu_percent(interval=None)

        vm = psutil.virtual_memory()
        snap.ram_percent      = vm.percent
        snap.ram_available_gb = vm.available / 1e9

        try:
            import sys
            disk = psutil.disk_usage('C:/' if sys.platform == 'win32' else '/')
            snap.disk_percent = disk.percent
            snap.disk_free_gb = disk.free / 1e9
        except Exception:
            pass

        try:
            batt = psutil.sensors_battery()
            if batt:
                snap.battery_percent = batt.percent
                snap.battery_plugged  = batt.power_plugged
        except Exception:
            pass

        # Network speed
        now = time.time()
        try:
            net = psutil.net_io_counters()
            if self._prev_net_bytes and now > self._prev_net_time:
                dt = now - self._prev_net_time
                snap.network_up_mbps   = (net.bytes_sent - self._prev_net_bytes[0]) / dt / 1e6
                snap.network_down_mbps = (net.bytes_recv - self._prev_net_bytes[1]) / dt / 1e6
            self._prev_net_bytes = (net.bytes_sent, net.bytes_recv)
            self._prev_net_time  = now
        except Exception:
            pass

        # GPU: try nvidia-smi first, then AMD/Windows perf counters
        if self._nvidia_available is not False:
            self._collect_gpu(snap)
        if not snap.gpu_name and self._amd_available is not False:
            self._collect_gpu_amd(snap)

        return snap

    def _collect_gpu(self, snap: SystemSnapshot):
        """Query nvidia-smi. Marks unavailable on first failure."""
        try:
            result = subprocess.run(
                ['nvidia-smi',
                 '--query-gpu=utilization.gpu,utilization.memory,temperature.gpu,name,memory.used,memory.total',
                 '--format=csv,noheader,nounits'],
                capture_output=True, text=True, timeout=4,
            )
            if result.returncode == 0 and result.stdout.strip():
                parts = result.stdout.strip().split(',')
                if len(parts) >= 6:
                    snap.gpu_percent        = float(parts[0].strip())
                    snap.gpu_memory_percent = float(parts[1].strip())
                    snap.gpu_temp_c         = float(parts[2].strip())
                    snap.gpu_name           = parts[3].strip()
                    used  = float(parts[4].strip())   # MB
                    total = float(parts[5].strip())   # MB
                    if total > 0:
                        snap.gpu_memory_percent = used / total * 100
                    snap.gpu_memory_used_gb = used / 1024
                    snap.thermal_throttling = snap.gpu_temp_c > 83
                    self._nvidia_available = True
            else:
                self._nvidia_available = False
        except FileNotFoundError:
            self._nvidia_available = False
        except Exception:
            pass  # transient error — try again next cycle

    def _collect_gpu_amd(self, snap: SystemSnapshot):
        """Query AMD GPU via Windows Performance Counters (PowerShell)."""
        import sys
        if sys.platform != 'win32':
            self._amd_available = False
            return
        try:
            # One-time: get GPU name + total VRAM from WMI
            if not self._amd_gpu_name:
                wmi_result = subprocess.run(
                    ['powershell', '-NoProfile', '-Command',
                     'Get-WmiObject Win32_VideoController | Where-Object { $_.AdapterCompatibility -like "*AMD*" -or $_.Name -like "*Radeon*" } | Select-Object -First 1 | ForEach-Object { "$($_.Name)|$($_.AdapterRAM)" }'],
                    capture_output=True, text=True, timeout=5,
                )
                if wmi_result.returncode == 0 and '|' in wmi_result.stdout:
                    parts = wmi_result.stdout.strip().split('|')
                    self._amd_gpu_name = parts[0].strip()
                    raw_vram = float(parts[1].strip()) if parts[1].strip().isdigit() else 0
                    # WMI caps at 4 GB for 32-bit field; RX 6600 has 8 GB
                    self._amd_vram_total_bytes = max(raw_vram, 8 * 1024 ** 3)

            # GPU 3D utilization via perf counter
            ps_cmd = (
                '$u=((Get-Counter "\\GPU Engine(*engtype_3D)\\Utilization Percentage" -MaxSamples 1 -EA SilentlyContinue).CounterSamples | Measure-Object CookedValue -Sum).Sum;'
                '$v=((Get-Counter "\\GPU Adapter Memory(*phys_0)\\Dedicated Usage" -MaxSamples 1 -EA SilentlyContinue).CounterSamples | Where-Object { $_.InstanceName -notlike "*part*" } | Measure-Object CookedValue -Sum).Sum;'
                'Write-Output "$u|$v"'
            )
            result = subprocess.run(
                ['powershell', '-NoProfile', '-Command', ps_cmd],
                capture_output=True, text=True, timeout=8,
            )
            if result.returncode == 0 and '|' in result.stdout:
                parts = result.stdout.strip().split('|')
                gpu_util  = float(parts[0].strip() or 0) if parts[0].strip() else 0.0
                vram_used = float(parts[1].strip() or 0) if len(parts) > 1 and parts[1].strip() else 0.0

                snap.gpu_name          = self._amd_gpu_name or 'AMD GPU'
                snap.gpu_percent       = min(gpu_util, 100.0)
                snap.gpu_memory_used_gb = vram_used / (1024 ** 3)
                if self._amd_vram_total_bytes > 0:
                    snap.gpu_memory_percent = min(vram_used / self._amd_vram_total_bytes * 100, 100.0)

                # Temperature: try pyamdgpuinfo if available
                try:
                    import pyamdgpuinfo
                    dev = pyamdgpuinfo.get_gpu(0)
                    snap.gpu_temp_c = dev.query_temperature()
                except Exception:
                    pass

                self._amd_available = True
            else:
                self._amd_available = False
        except FileNotFoundError:
            self._amd_available = False
        except Exception:
            pass

    async def _check_alerts(self):
        snap   = self._snapshot
        alerts = []

        def alert(key: str, msg: str):
            if key not in self._alerted:
                self._alerted.add(key)
                alerts.append(msg)

        def clear_alert(key: str):
            self._alerted.discard(key)

        if snap.cpu_percent > 90:
            alert('cpu_high', f"CPU at {snap.cpu_percent:.0f}% — system under heavy load.")
        else:
            clear_alert('cpu_high')

        if snap.ram_percent > 90:
            alert('ram_high', f"RAM at {snap.ram_percent:.0f}% — only {snap.ram_available_gb:.1f}GB free.")
        else:
            clear_alert('ram_high')

        if snap.gpu_temp_c > 83:
            alert('gpu_thermal', f"GPU temperature {snap.gpu_temp_c:.0f}°C — thermal throttling possible.")
        else:
            clear_alert('gpu_thermal')

        if snap.is_low_battery:
            alert('battery', f"Battery at {snap.battery_percent:.0f}% and unplugged.")
        else:
            clear_alert('battery')

        if snap.disk_free_gb > 0 and snap.disk_free_gb < 5:
            alert('disk_low', f"Only {snap.disk_free_gb:.1f}GB disk remaining.")
        else:
            clear_alert('disk_low')

        if alerts and self._on_alert:
            for msg in alerts:
                await self._on_alert(msg)

    def recommend_model_size(self) -> str:
        snap = self._snapshot
        if snap.gpu_memory_percent > 80 or snap.cpu_percent > 80:
            return 'tiny'
        if snap.gpu_memory_percent > 60 or snap.cpu_percent > 60:
            return 'base'
        return 'small'

    def get_brain_context(self) -> str:
        snap = self._snapshot
        if snap.cpu_percent == 0:
            return ''
        lines = [f"SYSTEM: {snap.summary()}"]
        if snap.thermal_throttling:
            lines.append("  WARNING: Thermal throttling active")
        if snap.is_low_battery:
            lines.append(f"  WARNING: Low battery ({snap.battery_percent:.0f}%)")
        if snap.ram_percent > 85:
            lines.append("  WARNING: High RAM pressure")
        return '\n'.join(lines)


system_monitor = SystemMonitor()
