# CORVUS auto-launcher — starts backend (uvicorn) + frontend (Vite) hidden,
# only if not already running. Idempotent: safe to run repeatedly.
# Triggered at user logon by the "CORVUS_AutoStart" scheduled task.

$ErrorActionPreference = 'SilentlyContinue'
$root     = 'C:\Projects with Code\ai-assistant\corvus'
$backend  = Join-Path $root 'backend'
$frontend = Join-Path $root 'frontend'
$logDir   = Join-Path $root '.logs'
New-Item -ItemType Directory -Force -Path $logDir | Out-Null
$pyExe    = 'C:\Users\gamer\AppData\Local\Programs\Python\Python311\python.exe'

function IsListening($port) {
  $c = Get-NetTCPConnection -State Listen -LocalPort $port -ErrorAction SilentlyContinue
  return [bool]$c
}

# 1) Backend (uvicorn :8000) — start only if nothing is on the port already.
if (-not (IsListening 8000)) {
  $args = @('-m','uvicorn','main:app','--port','8000')
  Start-Process -FilePath $pyExe -ArgumentList $args `
    -WorkingDirectory $backend -WindowStyle Hidden `
    -RedirectStandardOutput (Join-Path $logDir 'backend.out.log') `
    -RedirectStandardError  (Join-Path $logDir 'backend.err.log')
}

# 2) Frontend (Vite :3000) — start npm dev hidden.
if (-not (IsListening 3000)) {
  # Use cmd to wrap npm so the hidden window actually persists.
  $cmd = "cd /d `"$frontend`" && npm run dev"
  Start-Process -FilePath 'cmd.exe' -ArgumentList @('/c', $cmd) `
    -WindowStyle Hidden `
    -RedirectStandardOutput (Join-Path $logDir 'frontend.out.log') `
    -RedirectStandardError  (Join-Path $logDir 'frontend.err.log')
}
