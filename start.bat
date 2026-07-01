@echo off
title CORVUS
color 0b

echo.
echo  ██████╗ ██████╗ ██████╗ ██╗   ██╗██╗   ██╗███████╗
echo  ██╔════╝██╔═══██╗██╔══██╗██║   ██║██║   ██║██╔════╝
echo  ██║     ██║   ██║██████╔╝██║   ██║██║   ██║███████╗
echo  ██║     ██║   ██║██╔══██╗╚██╗ ██╔╝██║   ██║╚════██║
echo  ╚██████╗╚██████╔╝██║  ██║ ╚████╔╝ ╚██████╔╝███████║
echo   ╚═════╝ ╚═════╝ ╚═╝  ╚═╝  ╚═══╝   ╚═════╝ ╚══════╝
echo.
echo  Cognitive Operations ^& Reasoning Virtual Unified System
echo  ─────────────────────────────────────────────────────────
echo.

REM Start backend in new window
start "CORVUS Backend" cmd /k "cd /d "%~dp0backend" && call venv\Scripts\activate.bat && python main.py"

REM Wait for backend to start
timeout /t 3 /nobreak >nul

REM Start frontend in new window
start "CORVUS Frontend" cmd /k "cd /d "%~dp0frontend" && npm run dev"

REM Wait for frontend to start
timeout /t 4 /nobreak >nul

REM Open browser
start "" "http://localhost:3000"

echo  CORVUS is starting...
echo  Backend:  http://localhost:8000
echo  Frontend: http://localhost:3000
echo.
echo  Close this window when done.
pause
