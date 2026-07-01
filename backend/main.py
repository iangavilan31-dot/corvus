"""
CORVUS — Cognitive Operations & Reasoning Virtual Unified System
Backend entry point.
"""
import sys
import asyncio
from contextlib import asynccontextmanager

# Force UTF-8 on Windows so arrow/emoji chars in print() don't crash the process
if hasattr(sys.stdout, 'reconfigure'):
    sys.stdout.reconfigure(encoding='utf-8', errors='replace')
if hasattr(sys.stderr, 'reconfigure'):
    sys.stderr.reconfigure(encoding='utf-8', errors='replace')

from fastapi import FastAPI, WebSocket
from fastapi.middleware.cors import CORSMiddleware
from rich.console import Console
from rich.panel import Panel

from api.routes import router
from api.mobile_capture import mobile_router
from api.websocket_handler import handle_websocket, start_subsystems
from core.config import settings
from core.obsidian import vault
from core.onnx_pipeline import onnx_pipeline

console = Console()


@asynccontextmanager
async def lifespan(app: FastAPI):
    console.print(Panel.fit(
        "[bold cyan]CORVUS[/] — Cognitive Operations & Reasoning Virtual Unified System\n"
        f"[dim]Serving {settings.user_name} | Port {settings.port}[/]\n"
        f"[dim]Vault: {settings.vault_dir}[/]",
        border_style="cyan"
    ))
    await vault.log_system_event("CORVUS backend started")
    # Initialize ONNX pipeline in background — DirectML first-run can take 30-60s
    # Server stays responsive while GPU warms up
    asyncio.create_task(asyncio.to_thread(onnx_pipeline.initialize))
    start_subsystems()
    # Ambient observer: cheap event-driven attention. Starts paused if quiet
    # hours; pause/resume via /api/observer/*.
    try:
        from core.ambient_observer import observer
        observer.start()
    except Exception as e:
        console.print(f"[yellow]Observer not started: {e}[/]")
    # PRE-WARM llava so the first "Explain Reality" call isn't a 2-minute
    # cold-start wait. Tiny black frame, asks nothing — just forces the model
    # into VRAM with keep_alive so subsequent calls return in seconds.
    async def _warm_llava():
        try:
            import base64, io
            from PIL import Image
            import httpx
            img = Image.new('RGB', (32, 32), (8, 8, 8))
            b = io.BytesIO(); img.save(b, format='JPEG')
            frame = base64.b64encode(b.getvalue()).decode()
            async with httpx.AsyncClient(timeout=120.0) as client:
                await client.post(
                    f"{settings.ollama_base_url}/api/generate",
                    json={"model": "llava", "prompt": "ok",
                          "images": [frame], "stream": False,
                          "keep_alive": -1, "options": {"num_predict": 1}},
                )
            console.print("[green]Vision model (llava) warmed[/]")
        except Exception as e:
            console.print(f"[yellow]llava warm-up skipped: {e}[/]")
    asyncio.create_task(_warm_llava())
    yield
    console.print("[cyan]CORVUS[/] shutting down...")
    try:
        from core.ambient_observer import observer as _obs
        await _obs.stop()
    except Exception:
        pass
    await vault.log_system_event("CORVUS backend stopped")


app = FastAPI(
    title="CORVUS",
    description="Cognitive Operations & Reasoning Virtual Unified System",
    version="1.0.0",
    lifespan=lifespan,
)

app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],   # mobile on LAN needs unrestricted origin
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)

app.include_router(router)
app.include_router(mobile_router)


@app.websocket("/ws")
async def websocket_endpoint(ws: WebSocket):
    await handle_websocket(ws)


if __name__ == "__main__":
    import uvicorn
    uvicorn.run(
        "main:app",
        host="0.0.0.0",
        port=settings.port,
        reload=False,
        log_level="info",
    )
