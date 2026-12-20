# Builds installer\out\SlipstreamSetup-<version>.exe. Needed only on the machine that builds: uv, Node 20+, Inno Setup 6.
#   powershell -ExecutionPolicy Bypass -File installer\build.ps1            full build
#   powershell -ExecutionPolicy Bypass -File installer\build.ps1 -SkipRuntime   reuse the bundled Python from the last build
#   -NoInstaller  stop after installer\build\app (a folder you can run: installer\build\app\Slipstream.exe)
param([switch]$SkipRuntime, [switch]$NoInstaller)
$ErrorActionPreference = 'Stop'
$repo = Split-Path -Parent $PSScriptRoot
$stage = Join-Path $PSScriptRoot 'build\app'
Set-Location $repo

function Check($what) { if ($LASTEXITCODE -ne 0) { throw "$what failed (see above)." } }
function Step($m) { Write-Host "`n==> $m" -ForegroundColor Cyan }

$version = [regex]::Match((Get-Content backend\app\desktop_app.py -Raw), 'VERSION = "([\d.]+)"').Groups[1].Value
if (-not $version) { throw 'No VERSION in backend\app\desktop_app.py' }
$uv = (Get-Command uv -ErrorAction Stop).Source

Step 'Web app'
Push-Location web
npm ci --no-audit --no-fund --silent; Check 'npm ci'
npm run build --silent; Check 'npm run build'
Pop-Location

Step "Staging $stage"
if (Test-Path $stage) {
    Get-ChildItem $stage | Where-Object { -not ($SkipRuntime -and $_.Name -eq 'runtime') } | Remove-Item -Recurse -Force
}
New-Item -ItemType Directory -Force $stage | Out-Null
# Only files git knows about (or would add): never .env, backend\data, keys, venvs or logs.
$files = git ls-files --cached --others --exclude-standard -- backend/app backend/pc_control backend/eval/results backend/voice_agent.py `
    backend/requirements.txt desktop web/public .env.example LICENSE; Check 'git ls-files'
foreach ($file in $files) {
    if (-not (Test-Path -LiteralPath $file)) { continue }
    $to = Join-Path $stage $file
    New-Item -ItemType Directory -Force (Split-Path $to) | Out-Null
    Copy-Item -LiteralPath $file $to
}
Copy-Item -Recurse web\dist (Join-Path $stage 'web\dist')
$apk = 'android\app\build\outputs\apk\debug\app-debug.apk'
if (Test-Path $apk) { New-Item -ItemType Directory -Force (Join-Path $stage (Split-Path $apk)) | Out-Null; Copy-Item $apk (Join-Path $stage $apk) }

if (-not $SkipRuntime) {
    Step 'Bundled Python 3.11 with every package (a few minutes)'
    $tmp = Join-Path $PSScriptRoot 'build\python'
    & $uv python install 3.11 --install-dir $tmp --no-bin --no-registry; Check 'uv python install'
    $found = Get-ChildItem $tmp -Directory | Where-Object { Test-Path (Join-Path $_.FullName 'python.exe') } |
        Where-Object { -not ($_.Attributes -band [IO.FileAttributes]::ReparsePoint) } | Select-Object -First 1
    if (-not $found) { throw "uv installed no Python under $tmp" }
    New-Item -ItemType Directory -Force (Join-Path $stage 'runtime\bin') | Out-Null
    $py = Join-Path $stage 'runtime\python'
    Copy-Item -Recurse $found.FullName $py
    $reqs = Join-Path $PSScriptRoot 'build\requirements.txt'
    Get-Content backend\requirements.txt, desktop\requirements.txt | Where-Object { $_ -notmatch '^\s*pytest' } | Set-Content -Encoding ascii $reqs
    & $uv pip install --python (Join-Path $py 'python.exe') --break-system-packages -r $reqs; Check 'uv pip install'
    # the C++ runtime some packages need, beside python.exe, so a PC without the redistributable still works
    foreach ($dll in 'msvcp140.dll', 'msvcp140_1.dll') {
        if (-not (Test-Path (Join-Path $py $dll))) { Copy-Item (Join-Path $env:SystemRoot "System32\$dll") $py }
    }
    Copy-Item $uv, (Join-Path (Split-Path $uv) 'uvx.exe') (Join-Path $stage 'runtime\bin')      # PC control starts with uvx
}

Step 'Slipstream.exe'
$csc = Join-Path $env:SystemRoot 'Microsoft.NET\Framework64\v4.0.30319\csc.exe'
$info = Join-Path $PSScriptRoot 'build\version.cs'
"[assembly: System.Reflection.AssemblyVersion(""$version.0"")]`n[assembly: System.Reflection.AssemblyFileVersion(""$version.0"")]" | Set-Content -Encoding ascii $info
& $csc /nologo /target:winexe "/win32icon:desktop\assets\slipstream.ico" /reference:System.Windows.Forms.dll `
    "/out:$stage\Slipstream.exe" installer\launcher.cs $info; Check 'csc'

if ($NoInstaller) { Write-Host "`nStaged in $stage"; return }
Step 'Installer'
$iscc = @((Get-Command iscc -ErrorAction SilentlyContinue).Source, "$env:LOCALAPPDATA\Programs\Inno Setup 6\ISCC.exe",
    "${env:ProgramFiles(x86)}\Inno Setup 6\ISCC.exe") | Where-Object { $_ -and (Test-Path $_) } | Select-Object -First 1
if (-not $iscc) { throw 'Inno Setup 6 was not found: winget install JRSoftware.InnoSetup' }
& $iscc /Qp "/DAppVersion=$version" installer\slipstream.iss; Check 'ISCC'
Get-Item (Join-Path $PSScriptRoot "out\SlipstreamSetup-$version.exe") | Select-Object FullName, Length
