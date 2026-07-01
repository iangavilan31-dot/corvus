@echo off
title CORVUS — Ollama Setup
color 0B
echo.
echo  ██████╗ ██████╗ ██████╗ ██╗   ██╗███████╗
echo  ██╔════╝██╔═══██╗██╔══██╗██║   ██║██╔════╝
echo  ██║     ██║   ██║██████╔╝██║   ██║███████╗
echo  ██║     ██║   ██║██╔══██╗╚██╗ ██╔╝╚════██║
echo  ╚██████╗╚██████╔╝██║  ██║ ╚████╔╝ ███████║
echo   ╚═════╝ ╚═════╝ ╚═╝  ╚═╝  ╚═══╝  ╚══════╝
echo.
echo  OLLAMA + LOCAL AI MODEL SETUP
echo  ─────────────────────────────────────────
echo.

REM ── Check for existing Ollama installation ─────────────────────────────────
where ollama >nul 2>nul
if %ERRORLEVEL% EQU 0 (
    echo  [OK] Ollama is already installed.
    goto :pull_models
)

echo  [*] Installing Ollama via winget...
winget install Ollama.Ollama --silent --accept-package-agreements --accept-source-agreements
if %ERRORLEVEL% NEQ 0 (
    echo  [!] winget install failed. Trying direct download...
    echo  [*] Please download Ollama from: https://ollama.ai/download/windows
    echo  [*] Install it, then re-run this script.
    pause
    exit /b 1
)

echo  [OK] Ollama installed.
echo.

REM ── Start Ollama service ───────────────────────────────────────────────────
:pull_models
echo  [*] Starting Ollama service...
start /b ollama serve >nul 2>nul
timeout /t 3 /nobreak >nul

echo.
echo  ─────────────────────────────────────────
echo  PULLING REQUIRED MODELS
echo  ─────────────────────────────────────────
echo.

REM ── Primary chat model: qwen2.5 (4.7GB) ─────────────────────────────────
echo  [1/3] Pulling qwen2.5 (primary chat + coding model, ~4.7GB)...
echo        This powers CORVUS brain, code editing, study assist, and music theory.
echo.
ollama pull qwen2.5
if %ERRORLEVEL% NEQ 0 (
    echo  [!] qwen2.5 pull failed. Trying smaller fallback: qwen2.5:3b (~2GB)
    ollama pull qwen2.5:3b
)
echo.

REM ── Vision model: llava (4.5GB) ──────────────────────────────────────────
echo  [2/3] Pulling llava (vision model for sheet music + vision board analysis, ~4.5GB)...
echo        Required for: screenshot critique, gesture vision, study OCR vision.
echo.
ollama pull llava
if %ERRORLEVEL% NEQ 0 (
    echo  [!] llava pull failed. Trying moondream (~1.7GB — lighter vision model)
    ollama pull moondream
)
echo.

REM ── Embeddings model: nomic-embed-text (274MB) ───────────────────────────
echo  [3/3] Pulling nomic-embed-text (vector memory embeddings, ~274MB)...
echo        Powers ChromaDB semantic memory search.
echo.
ollama pull nomic-embed-text
echo.

REM ── Verify ────────────────────────────────────────────────────────────────
echo  ─────────────────────────────────────────
echo  INSTALLED MODELS:
echo  ─────────────────────────────────────────
ollama list
echo.

echo  ─────────────────────────────────────────
echo  SETUP COMPLETE
echo  ─────────────────────────────────────────
echo.
echo  Models ready:
echo    qwen2.5      → Chat, coding, analysis, study
echo    llava        → Vision (screenshots, sheet music, gestures)
echo    nomic-embed  → Semantic memory search
echo.
echo  To start CORVUS:
echo    1. Run: ollama serve     (or it auto-starts)
echo    2. Run: cd backend ^& uvicorn main:app --reload
echo    3. Run: cd frontend ^& npm run dev
echo.
echo  CORVUS is 100%% local. No API keys required.
echo  Estimated VRAM usage: ~6-8GB with all models loaded.
echo  ─────────────────────────────────────────
echo.
pause
