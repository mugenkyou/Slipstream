# Slipstream installer for Windows 10/11. One step:  powershell -ExecutionPolicy Bypass -File install.ps1
# It makes the Python environments, installs the packages, creates .env, builds the web app (if Node is installed),
# puts a "Slipstream" shortcut on the Desktop and starts Slipstream. Safe to run again.
$ErrorActionPreference = 'Stop'
$root = Split-Path -Parent $MyInvocation.MyCommand.Path
Set-Location $root

function Check($what) { if ($LASTEXITCODE -ne 0) { throw "$what failed (see the messages above). Nothing was deleted; fix it and run this again." } }
function Step($m) { Write-Host "`n==> $m" -ForegroundColor Cyan }
function Find-Python {
    foreach ($c in @(@('py','-3.11'), @('py','-3.12'), @('python'))) {
        try {
            $v = & $c[0] $c[1..($c.Length-1)] -c "import sys;print('%d.%d'%sys.version_info[:2])" 2>$null
            if ($LASTEXITCODE -eq 0 -and [version]$v -ge [version]'3.11') { return ,$c }
        } catch {}
    }
    return $null
}

Step 'Checking Python 3.11 or newer'
$py = Find-Python
if (-not $py) { throw 'Python 3.11+ was not found. Install it from https://www.python.org/downloads/ (tick "Add python.exe to PATH") and run this again.' }
$pyExe = $py[0]; $pyArgs = @(); if ($py.Length -gt 1) { $pyArgs = $py[1..($py.Length-1)] }

Step 'Backend environment (about 2 minutes the first time)'
if (-not (Test-Path 'backend\.venv\Scripts\python.exe')) { & $pyExe @pyArgs -m venv backend\.venv }
& backend\.venv\Scripts\python.exe -m pip install --quiet --upgrade pip
& backend\.venv\Scripts\python.exe -m pip install --quiet -r backend\requirements.txt
Check 'Installing the backend packages'

Step 'Desktop app environment (the Slipstream bar and the round orb)'
if (-not (Test-Path 'desktop\.venv\Scripts\python.exe')) { & $pyExe @pyArgs -m venv desktop\.venv }
& desktop\.venv\Scripts\python.exe -m pip install --quiet --upgrade pip
& desktop\.venv\Scripts\python.exe -m pip install --quiet -r desktop\requirements.txt
Check 'Installing the desktop packages'

if ($args -contains '-Voice') {
    Step 'Hands-free voice (optional): its own environment; the speech model downloads on first use'
    if (-not (Test-Path 'desktop\voice\.venv\Scripts\python.exe')) { & $pyExe @pyArgs -m venv desktop\voice\.venv }
    & desktop\voice\.venv\Scripts\python.exe -m pip install --quiet -r desktop\voice\requirements.txt
    Check 'Installing the voice packages'
}

Step 'Settings file'
if (-not (Test-Path '.env')) { Copy-Item '.env.example' '.env'; Write-Host 'Created .env. You will paste your keys inside the app (Settings > AI and models); nothing to edit by hand.' }
else { Write-Host '.env already exists, left as it is.' }

Step 'Web app'
if (Get-Command npm -ErrorAction SilentlyContinue) {      # always rebuilt, so an upgrade never serves the old app
    Push-Location web
    npm ci --no-audit --no-fund --silent; Check 'Installing the web packages'
    npm run build --silent; Check 'Building the web app'
    Pop-Location
}
else { Write-Host 'Node.js is not installed, so the full web app was skipped. The Slipstream bar and every voice command still work. Install Node 20+ and run this again to add it.' }

if ($args -notcontains '-NoShortcut') {
    Step 'Desktop shortcut'
    & powershell -ExecutionPolicy Bypass -File desktop\install_shortcuts.ps1
}
if ($args -contains '-NoStart') { Write-Host "`nInstalled. Not started (-NoStart)."; return }

Step 'Starting Slipstream'
Start-Process -FilePath 'desktop\.venv\Scripts\pythonw.exe' -ArgumentList ('"' + (Join-Path $root 'desktop\launch_slipstream.pyw') + '"') -WorkingDirectory $root
Write-Host 'Waiting for Slipstream to start...'
for ($i = 0; $i -lt 30; $i++) { try { Invoke-WebRequest http://127.0.0.1:8080/health -UseBasicParsing -TimeoutSec 2 | Out-Null; break } catch { Start-Sleep 1 } }
Start-Process 'http://localhost:8080/app2/#you'     # Settings > AI and models: where you paste your keys (all optional)
Write-Host "`nSlipstream is starting. Look for the bar at the top right of your screen, then say or type:" -ForegroundColor Green
Write-Host '    Hey Slipstream, open YouTube, GitHub and Maps, and open the calculator' -ForegroundColor Green
Write-Host 'Next time, double-click "Slipstream" on your Desktop.'
