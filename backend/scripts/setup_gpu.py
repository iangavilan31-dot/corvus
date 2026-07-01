"""
CORVUS GPU Setup — one-shot installer for DirectML + ONNX pose model.

Run this ONCE before starting CORVUS on the AMD RX 6600:
    python scripts/setup_gpu.py

What it does:
  1. Uninstalls plain onnxruntime (conflicts with directml variant)
  2. Installs onnxruntime-directml (DirectX 12 acceleration — works on AMD/Intel/NVIDIA)
  3. Installs ultralytics (YOLOv8 model download + export)
  4. Downloads yolov8n-pose.pt (7 MB from ultralytics CDN)
  5. Exports to ONNX at backend/models/yolov8n-pose.onnx
  6. Verifies DirectML provider is detected

Safe to re-run — skips steps that are already done.
"""
import io
import subprocess
import sys
from pathlib import Path

# Force UTF-8 stdout on Windows so checkmark/cross chars print correctly
if sys.stdout.encoding and sys.stdout.encoding.lower() != "utf-8":
    sys.stdout = io.TextIOWrapper(sys.stdout.buffer, encoding="utf-8", errors="replace")

_MODELS_DIR = Path(__file__).parent.parent / "models"
_POSE_ONNX  = _MODELS_DIR / "yolov8n-pose.onnx"


def _pip(*args: str) -> int:
    return subprocess.call([sys.executable, "-m", "pip", *args])


def step_install_directml() -> None:
    print("\n[1/4] Installing onnxruntime-directml...")
    _pip("uninstall", "-y", "onnxruntime")
    result = _pip("install", "onnxruntime-directml>=1.20.0", "--quiet")
    if result != 0:
        print("      WARNING: onnxruntime-directml install failed — CPU fallback will be used.")
    else:
        print("      ✓ onnxruntime-directml installed")


def step_install_ultralytics() -> None:
    print("\n[2/4] Checking ultralytics...")
    try:
        import ultralytics  # noqa
        print("      ✓ ultralytics already installed")
    except ImportError:
        result = _pip("install", "ultralytics>=8.3.0", "--quiet")
        if result != 0:
            print("      ERROR: ultralytics install failed — cannot export ONNX model")
            sys.exit(1)
        print("      ✓ ultralytics installed")


def step_export_onnx() -> None:
    print("\n[3/4] Exporting YOLOv8n-pose to ONNX...")
    _MODELS_DIR.mkdir(parents=True, exist_ok=True)

    if _POSE_ONNX.exists():
        size_mb = _POSE_ONNX.stat().st_size / 1_048_576
        print(f"      ✓ Already exists: {_POSE_ONNX}  ({size_mb:.1f} MB) — skipping")
        return

    try:
        from ultralytics import YOLO
        model = YOLO("yolov8n-pose.pt")   # downloads ~7 MB if not cached
        model.export(
            format="onnx",
            imgsz=640,
            opset=17,
            simplify=True,
        )

        # ultralytics exports to CWD — move to models/
        exported = Path("yolov8n-pose.onnx")
        if not exported.exists():
            # some versions place it beside the .pt
            pt_path = Path.home() / ".cache" / "ultralytics" / "assets" / "yolov8n-pose.onnx"
            exported = pt_path if pt_path.exists() else exported

        if exported.exists():
            exported.rename(_POSE_ONNX)
            size_mb = _POSE_ONNX.stat().st_size / 1_048_576
            print(f"      ✓ Exported to {_POSE_ONNX}  ({size_mb:.1f} MB)")
        else:
            print(f"      ERROR: Export succeeded but couldn't locate output file.")
            print(f"             Copy yolov8n-pose.onnx manually to:  {_MODELS_DIR}")
            sys.exit(1)

    except Exception as exc:
        print(f"      ERROR: Export failed — {exc}")
        sys.exit(1)


def step_restore_directml() -> None:
    """
    ultralytics auto-installs plain onnxruntime during ONNX export,
    which overwrites and breaks onnxruntime-directml.
    Force-reinstall directml after the export to restore GPU support.
    """
    print("\n[3b] Restoring onnxruntime-directml (ultralytics may have clobbered it)...")
    _pip("uninstall", "-y", "onnxruntime")
    result = _pip("install", "onnxruntime-directml>=1.20.0", "--force-reinstall", "--no-deps")
    if result != 0:
        print("      WARNING: directml restore failed — check pip output above")
    else:
        print("      OK: onnxruntime-directml restored")


def step_verify() -> None:
    print("\n[4/4] Verifying DirectML detection...")
    try:
        import onnxruntime as ort
        providers = list(ort.get_available_providers())
        if "DmlExecutionProvider" in providers:
            print("      ✓ DirectML detected — AMD RX 6600 will be used for ONNX inference")
        else:
            print("      ✗ DirectML NOT detected — ONNX will run on CPU")
            print(f"        Available providers: {providers}")
            print("        Ensure Windows 10/11 with DirectX 12 drivers is installed.")
    except ImportError:
        print("      ERROR: onnxruntime not importable after install")


def main() -> None:
    print("=" * 60)
    print("  CORVUS GPU Setup — AMD RX 6600 / DirectML")
    print("=" * 60)

    step_install_directml()
    step_install_ultralytics()
    step_export_onnx()
    step_restore_directml()
    step_verify()

    print("\n" + "=" * 60)
    print("  Setup complete.")
    print("  Start CORVUS with:  scripts/start_corvus.ps1")
    print("=" * 60)


if __name__ == "__main__":
    main()
