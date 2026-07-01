import { useMemo } from 'react'
import type { SystemStats, ActivityEntry } from '../../types/corvus'

interface Props {
  systemStats: SystemStats | null
  activities:  ActivityEntry[]
  latencyMs:   number
}

function Bar({ value, max = 100, warn = 70, crit = 90 }: { value: number; max?: number; warn?: number; crit?: number }) {
  const pct   = Math.min(100, (value / max) * 100)
  const color = value >= crit ? '#FF3355' : value >= warn ? '#FF9500' : '#00D4FF'
  return (
    <div className="lh-bar-track">
      <div className="lh-bar-fill" style={{ width: `${pct}%`, background: color, boxShadow: `0 0 6px ${color}88` }} />
    </div>
  )
}

function Metric({ label, value, unit = '', pct, warn, crit }: {
  label: string; value: string | number; unit?: string; pct?: number; warn?: number; crit?: number
}) {
  return (
    <div className="lh-metric">
      <div className="lh-metric-row">
        <span className="lh-label">{label}</span>
        <span className="lh-value">{value}<span className="lh-unit">{unit}</span></span>
      </div>
      {pct !== undefined && <Bar value={pct} warn={warn} crit={crit} />}
    </div>
  )
}

export function LeftHUD({ systemStats: s, activities, latencyMs }: Props) {
  const recent = useMemo(
    () => [...activities].reverse().slice(0, 18),
    [activities],
  )

  return (
    <div className="jarvis-left">
      {/* ── System Vitals ── */}
      <div className="lh-section">
        <div className="lh-section-title">◈ SYSTEM VITALS</div>

        <Metric label="CPU"       value={s ? Math.round(s.cpu) : '--'}   unit="%" pct={s?.cpu ?? 0}     warn={70} crit={90} />
        <Metric label="RAM"       value={s ? Math.round(s.ram) : '--'}   unit="%" pct={s?.ram ?? 0}     warn={75} crit={90} />
        <Metric label="GPU"       value={s ? Math.round(s.gpu) : '--'}   unit="%" pct={s?.gpu ?? 0}     warn={80} crit={95} />
        <Metric label="VRAM"      value={s ? (s.gpu_mem_gb ?? 0).toFixed(1) : '--'} unit="GB" pct={s?.gpu_mem ?? 0} warn={75} crit={90} />
        <Metric label="GPU TEMP"  value={s ? Math.round(s.gpu_temp) : '--'} unit="°C" pct={s?.gpu_temp ?? 0} warn={75} crit={90} />
        <Metric label="LATENCY"   value={latencyMs > 0 ? latencyMs : '--'} unit="ms" />
        {s?.gpu_name && (
          <div className="lh-gpu-name">{s.gpu_name.replace(/NVIDIA|AMD|Intel/gi, '').trim()}</div>
        )}
        {s?.perf_mode && s.perf_mode !== 'NORMAL' && (
          <div className="lh-perf-badge" data-mode={s.perf_mode}>
            ⚡ {s.perf_mode} MODE
          </div>
        )}
      </div>

      {/* ── Telemetry ── */}
      <div className="lh-section lh-grow">
        <div className="lh-section-title">◎ TELEMETRY</div>
        <div className="lh-log">
          {recent.length === 0 && (
            <div className="lh-log-empty">Awaiting events...</div>
          )}
          {recent.map(entry => (
            <div key={entry.id} className={`lh-log-entry lt-${entry.type}`}>
              <span className="lh-log-time">
                {new Date(entry.timestamp).toLocaleTimeString('en-GB', { hour12: false })}
              </span>
              <span className="lh-log-text">{entry.content}</span>
            </div>
          ))}
        </div>
      </div>
    </div>
  )
}
