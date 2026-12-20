# Removes what install.ps1 made. Your settings (.env), memory and data (backend\data) and voiceprint stay.
#   powershell -ExecutionPolicy Bypass -File uninstall.ps1              keep your data
#   powershell -ExecutionPolicy Bypass -File uninstall.ps1 -RemoveData  also delete it (you must type DELETE)
param([switch]$RemoveData)
$ErrorActionPreference = 'Stop'
$root = Split-Path -Parent $MyInvocation.MyCommand.Path

$running = Get-CimInstance Win32_Process -Filter "Name like 'python%'" | Where-Object { $_.ExecutablePath -like "$root\*" }
if ($running) { throw 'Slipstream is still running from this folder. Quit it first, then run this again.' }

# the "start when I sign in" entry, only if it points at this folder
$runKey = 'HKCU:\Software\Microsoft\Windows\CurrentVersion\Run'
$run = (Get-ItemProperty $runKey -ErrorAction SilentlyContinue).Slipstream
if ($run -and $run -like "*$root\*") { Remove-ItemProperty $runKey -Name Slipstream; 'removed the sign-in startup entry' }

$shell = New-Object -ComObject WScript.Shell
foreach ($dir in [Environment]::GetFolderPath('Desktop'), [Environment]::GetFolderPath('Programs')) {
    $path = Join-Path $dir 'Slipstream.lnk'
    if ((Test-Path $path) -and $shell.CreateShortcut($path).WorkingDirectory -eq $root) { Remove-Item $path; "removed $path" }
}
foreach ($rel in 'backend\.venv', 'desktop\.venv', 'desktop\voice\.venv', 'desktop\voice\models', 'web\node_modules', 'web\dist') {
    $path = Join-Path $root $rel
    if (Test-Path $path) { Remove-Item -Recurse -Force $path; "removed $rel" }
}
if ($RemoveData) {
    $data = @((Join-Path $root '.env'), (Join-Path $root 'backend\data'), (Join-Path $HOME '.slipstream\voiceprint.bin')) | Where-Object { Test-Path $_ }
    if ($data) {
        "`nThis permanently deletes your keys, memory and history:"; $data
        if ((Read-Host 'Type DELETE to confirm') -ceq 'DELETE') { $data | ForEach-Object { Remove-Item -Recurse -Force $_; "removed $_" } }
        else { 'Kept your data.' }
    }
} else { "`nKept .env and backend\data. To upgrade: git pull, then run install.ps1 again." }
