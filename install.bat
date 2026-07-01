@echo off
title CORVUS Install
color 0b
echo.
echo  ╔══════════════════════════════════════════╗
echo  ║         CORVUS — Install Script          ║
echo  ╚══════════════════════════════════════════╝
echo.

echo [1/4] Setting up Python backend...
cd /d "%~dp0backend"

if not exist ".env" (
    copy .env.example .env
    echo  .env created — edit it to configure CORVUS
)

python -m venv venv 2>nul
call venv\Scripts\activate.bat
pip install -r requirements.txt
echo  Installing Playwright browser...
playwright install chromium

echo.
echo [2/4] Setting up Node frontend...
cd /d "%~dp0frontend"
call npm install

echo.
echo [3/4] Creating vault structure...
cd /d "%~dp0"
if not exist "vault\Sessions" mkdir "vault\Sessions"
if not exist "vault\Objects" mkdir "vault\Objects"
if not exist "vault\Observations" mkdir "vault\Observations"
if not exist "vault\Conversations" mkdir "vault\Conversations"
if not exist "vault\Neural" mkdir "vault\Neural"
if not exist "memory" mkdir "memory"

echo.
echo [4/4] Checking Ollama...
ollama --version >nul 2>&1
if %errorlevel% neq 0 (
    echo  WARNING: Ollama not found.
    echo  Install from: https://ollama.com/download
    echo  Then run: ollama pull qwen2.5
    echo             ollama pull llava
) else (
    echo  Ollama found. Pulling default models...
    ollama pull qwen2.5
    ollama pull llava
)

echo.
echo  ╔══════════════════════════════════════════╗
echo  ║         Install complete!                ║
echo  ║  Run start.bat to launch CORVUS          ║
echo  ╚══════════════════════════════════════════╝
echo.
pause
