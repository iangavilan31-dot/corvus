"""
Downloads and exports Whisper tiny.en to ONNX format for DirectML (AMD RX 6600).

Run once:
    cd backend
    python scripts/setup_whisper_onnx.py

Requires:
    pip install optimum[onnxruntime] huggingface_hub

Output:
    backend/models/whisper-tiny-en-onnx/
        encoder_model.onnx       (~40 MB)
        decoder_model.onnx       (~30 MB)
        decoder_with_past_model.onnx  (~30 MB)
        config.json
        tokenizer.json
        ...
"""
import sys
from pathlib import Path

OUTPUT_DIR = Path(__file__).parent.parent / "models" / "whisper-tiny-en-onnx"


def _patch_optimum_dml_check():
    """
    optimum doesn't list onnxruntime-directml as a recognized distribution.
    Patch the availability flag so export works with our DirectML install.
    """
    try:
        import onnxruntime  # verify it's importable
        import optimum.utils.import_utils as _iu
        if not _iu._onnxruntime_available:
            _iu._onnxruntime_available = True
            # Also patch the function that downstream code calls
            from optimum import utils as _ou
            _ou._onnxruntime_available = True
    except Exception:
        pass


def main():
    print("CORVUS Whisper ONNX Setup")
    print("=" * 50)

    # Check optimum available
    try:
        _patch_optimum_dml_check()
        from optimum.onnxruntime import ORTModelForSpeechSeq2Seq
        print("[OK] optimum[onnxruntime] available")
    except ImportError:
        print("[ERROR] optimum not installed.")
        print("Run:  pip install optimum-onnx huggingface_hub")
        sys.exit(1)

    if OUTPUT_DIR.exists() and (OUTPUT_DIR / "encoder_model.onnx").exists():
        print(f"[OK] Model already exists at {OUTPUT_DIR}")
        print("     Delete the folder and re-run to force re-export.")
        return

    OUTPUT_DIR.mkdir(parents=True, exist_ok=True)
    print(f"Exporting openai/whisper-tiny.en -> {OUTPUT_DIR}")
    print("(First run downloads ~150 MB from HuggingFace, then exports to ONNX)")
    print()

    try:
        model = ORTModelForSpeechSeq2Seq.from_pretrained(
            "openai/whisper-tiny.en",
            export=True,
            # Export decoder_with_past for efficient KV-cache decoding
        )
        model.save_pretrained(str(OUTPUT_DIR))

        # Also save tokenizer + feature extractor config
        from transformers import WhisperFeatureExtractor, WhisperTokenizer
        feat = WhisperFeatureExtractor.from_pretrained("openai/whisper-tiny.en")
        tok  = WhisperTokenizer.from_pretrained("openai/whisper-tiny.en")
        feat.save_pretrained(str(OUTPUT_DIR))
        tok.save_pretrained(str(OUTPUT_DIR))

        print()
        print("[OK] Export complete!")
        files = list(OUTPUT_DIR.glob("*.onnx"))
        for f in files:
            size_mb = f.stat().st_size / 1e6
            print(f"     {f.name:<45} {size_mb:.1f} MB")
        print()
        print("Start CORVUS — it will use GPU Whisper automatically.")

    except Exception as e:
        print(f"[ERROR] Export failed: {e}")
        import traceback
        traceback.print_exc()
        sys.exit(1)


if __name__ == "__main__":
    main()
