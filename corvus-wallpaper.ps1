# CORVUS Wallpaper — launch NOVA as a borderless, chromeless app window on a
# chosen monitor, Wallpaper-Engine style. Idle 90s and it becomes a living
# wallpaper (clock + slowly-rotating memory brain + whispers of your notes);
# touch anything and the full HUD returns.
#
#   .\corvus-wallpaper.ps1              # portrait side monitor (default)
#   .\corvus-wallpaper.ps1 -Monitor 0   # primary monitor
#
# To run at logon alongside the servers, add to the CORVUS_AutoStart task:
#   powershell -ExecutionPolicy Bypass -File "<this file>"
param([int]$Monitor = 1)

$url = 'http://localhost:3000/brain'

# Wait for the frontend to be up (start_corvus.ps1 may still be booting it)
$deadline = (Get-Date).AddSeconds(60)
while ((Get-Date) -lt $deadline) {
  $up = Get-NetTCPConnection -State Listen -LocalPort 3000 -ErrorAction SilentlyContinue
  if ($up) { break }
  Start-Sleep -Seconds 2
}

# Monitor geometry
Add-Type -AssemblyName System.Windows.Forms
$screens = [System.Windows.Forms.Screen]::AllScreens
if ($Monitor -ge $screens.Count) { $Monitor = 0 }
$b = $screens[$Monitor].Bounds
Write-Host "CORVUS wallpaper -> monitor $Monitor ($($b.Width)x$($b.Height) at $($b.X),$($b.Y))"

# Chrome preferred (app mode = zero browser chrome), Edge fallback
$chrome = @(
  "$env:ProgramFiles\Google\Chrome\Application\chrome.exe",
  "${env:ProgramFiles(x86)}\Google\Chrome\Application\chrome.exe",
  "$env:LocalAppData\Google\Chrome\Application\chrome.exe"
) | Where-Object { Test-Path $_ } | Select-Object -First 1
$edge = "$env:ProgramFiles (x86)\Microsoft\Edge\Application\msedge.exe"
$exe = if ($chrome) { $chrome } elseif (Test-Path $edge) { $edge } else { $null }
if (-not $exe) { Start-Process $url; exit }

& $exe --app=$url --start-fullscreen `
  --window-position="$($b.X),$($b.Y)" --window-size="$($b.Width),$($b.Height)" `
  --autoplay-policy=no-user-gesture-required `
  --user-data-dir="$env:LocalAppData\CorvusWallpaper"
