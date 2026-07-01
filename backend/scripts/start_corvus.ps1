# CORVUS Startup Script — AMD RX 6600 / RDNA2 (Windows)
#
# Sets ROCm/HIP env vars so Ollama uses the GPU, then starts:
#   1. Ollama (if not already running)
#   2. CORVUS backend (uvicorn)
#
# Usage:  .\scripts\start_corvus.ps1
# Stop:   Ctrl+C  (stops uvicorn; Ollama keeps running — kill it in Task Manager if needed)

Set-StrictMode -Version Latest
$ErrorActionPreference = "Stop"

# ── AMD ROCm / HIP env vars for RX 6600 (gfx1032 / RDNA2) ───────────────────
# HSA_OVERRIDE_GFX_VERSION tells the HIP runtime to treat this card as gfx1032.
# Without it, ROCm may not recognize the RX 6600 and fall back to CPU.
$env:HSA_OVERRIDE_GFX_VERSION = "10.3.2"
$env:HIP_VISIBLE_DEVICES      = "0"         # first GPU (RX 6600)
$env:OLLAMA_NUM_GPU            = "999"       # put all transformer layers on GPU
$env:OLLAMA_FLASH_ATTENTION    = "1"        # faster attention (less VRAM bandwidth)
$env:OLLAMA_MAX_LOADED_MODELS  = "1"        # only one LLM in VRAM at a time

Write-Host "[CORVUS] AMD RX 6600 GPU env vars set" -ForegroundColor Cyan
Write-Host "         HSA_OVERRIDE_GFX_VERSION = $env:HSA_OVERRIDE_GFX_VERSION"
Write-Host "         OLLAMA_NUM_GPU           = $env:OLLAMA_NUM_GPU"

# ── Start Ollama if not already running ───────────────────────────────────────
$ollamaRunning = $false
try {
    $response = Invoke-WebRequest -Uri "http://localhost:11434/api/tags" -UseBasicParsing -TimeoutSec 2 -ErrorAction Stop
    if ($response.StatusCode -eq 200) { $ollamaRunning = $true }
} catch { }

if (-not $ollamaRunning) {
    Write-Host "[CORVUS] Starting Ollama..." -ForegroundColor Yellow
    Start-Process -FilePath "ollama" -ArgumentList "serve" -WindowStyle Hidden
    # Wait up to 15 s for Ollama to come up
    $waited = 0
    while ($waited -lt 15) {
        Start-Sleep -Seconds 1
        $waited++
        try {
            $r = Invoke-WebRequest -Uri "http://localhost:11434/api/tags" -UseBasicParsing -TimeoutSec 1 -ErrorAction Stop
            if ($r.StatusCode -eq 200) {
                Write-Host "[CORVUS] Ollama is online (${waited}s)" -ForegroundColor Green
                $ollamaRunning = $true
                break
            }
        } catch { }
    }
    if (-not $ollamaRunning) {
        Write-Warning "[CORVUS] Ollama did not start within 15 s — LLM features will be unavailable"
    }
} else {
    Write-Host "[CORVUS] Ollama already running" -ForegroundColor Green
}

# ── Resolve paths ─────────────────────────────────────────────────────────────
$scriptDir  = Split-Path -Parent $MyInvocation.MyCommand.Path
$backendDir = Split-Path -Parent $scriptDir

Push-Location $backendDir

# ── Start CORVUS backend ──────────────────────────────────────────────────────
Write-Host "[CORVUS] Starting backend  (Ctrl+C to stop)..." -ForegroundColor Cyan
Write-Host "         http://localhost:8000"

try {
    & uvicorn main:app --reload --port 8000 --host 0.0.0.0
} finally {
    Pop-Location
}
