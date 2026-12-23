# Installs the built release for real and checks it: install, start, use, upgrade, uninstall, reinstall, portable copy.
#   powershell -ExecutionPolicy Bypass -File installer\verify.ps1 -Dir installer\out [-Full]
# -Full also installs a speech engine, starts PC control and opens Notepad (downloads about 600 MB).
# It refuses to run where Slipstream is installed or has data, and removes what it made.
param([Parameter(Mandatory)][string]$Dir, [switch]$Full, [string]$Shots = '')
$ErrorActionPreference = 'Stop'
$Dir = (Resolve-Path $Dir).Path
$setup = Get-ChildItem $Dir -Filter 'Slipstream-Setup-*.exe' | Select-Object -First 1
$zip = Get-ChildItem $Dir -Filter 'Slipstream-Portable-*.zip' | Select-Object -First 1
$version = $setup.BaseName -replace '^Slipstream-Setup-', ''
$app = Join-Path $env:LOCALAPPDATA 'Programs\Slipstream'
$userHome = Join-Path $env:LOCALAPPDATA 'Slipstream'
$data = Join-Path $userHome 'data'
$to = Join-Path $env:LOCALAPPDATA 'Temp\Slipstream portable check'      # not $env:TEMP: that can be a short path (RUNNER~1), which never matches a process's path
$uninstallKey = 'HKCU:\Software\Microsoft\Windows\CurrentVersion\Uninstall\{6E0B5C1E-3A6B-4C55-9D2F-5B7A1C9E4F21}_is1'
$links = @((Join-Path ([Environment]::GetFolderPath('Programs')) 'Slipstream.lnk'), (Join-Path ([Environment]::GetFolderPath('Desktop')) 'Slipstream.lnk'))
if ((Test-Path $app) -or (Test-Path $uninstallKey) -or (Test-Path "$userHome\*") -or ($links | Where-Object { Test-Path $_ })) {
    throw 'Slipstream is already installed here or has data here. This check needs a PC (or user) without it.'
}
# Like a PC with no developer tools, started from somewhere else
$env:PATH = "$env:SystemRoot\System32;$env:SystemRoot;$env:SystemRoot\System32\Wbem;$env:SystemRoot\System32\WindowsPowerShell\v1.0"
Get-ChildItem env: | Where-Object Name -match '^(PYTHON|UV_|NODE|VIRTUAL_ENV|DATA_DIR|APP_TOKEN|PORT$|.*_API_KEY$)' | ForEach-Object { Remove-Item "env:$($_.Name)" }
Set-Location "$env:SystemDrive\"

$script:token = ''; $script:url = ''
function Ok($what, $value) { if (-not $value) { throw "FAILED: $what" }; Write-Host "  ok  $what" }
function Wait($what, [int]$seconds, [scriptblock]$test) {
    $end = (Get-Date).AddSeconds($seconds)
    do { $r = try { & $test } catch { $null }; if ($r) { Write-Host "  ok  $what"; return $r }; Start-Sleep -Milliseconds 700 } while ((Get-Date) -lt $end)
    throw "FAILED: $what (waited $seconds s)"
}
function Api($method, $path, $body) {
    $a = @{ Method = $method; Uri = "$url/api/v1$path"; Headers = @{ 'X-Equal-Token' = $token }; TimeoutSec = 90 }
    if ($null -ne $body) { $a.Body = ($body | ConvertTo-Json -Depth 5); $a.ContentType = 'application/json' }
    Invoke-RestMethod @a
}
function Ours($root) { Get-CimInstance Win32_Process | Where-Object { $_.ExecutablePath -and $_.ExecutablePath.StartsWith($root, 'OrdinalIgnoreCase') } }
Add-Type @'
using System; using System.Collections.Generic; using System.Runtime.InteropServices; using System.Text;
public static class Win {
  delegate bool Each(IntPtr h, IntPtr l);
  [DllImport("user32.dll")] static extern bool EnumWindows(Each e, IntPtr l);
  [DllImport("user32.dll")] static extern bool IsWindowVisible(IntPtr h);
  [DllImport("user32.dll")] static extern uint GetWindowThreadProcessId(IntPtr h, out uint p);
  [DllImport("user32.dll", CharSet = CharSet.Unicode)] static extern int GetWindowText(IntPtr h, StringBuilder s, int n);
  public static string[] Of(uint[] pids) {
    var found = new List<string>();
    EnumWindows((h, l) => { uint p; GetWindowThreadProcessId(h, out p); var s = new StringBuilder(200); GetWindowText(h, s, 200);
      if (Array.IndexOf(pids, p) >= 0 && s.Length > 0) found.Add((IsWindowVisible(h) ? "shown:" : "hidden:") + s); return true; }, IntPtr.Zero);
    return found.ToArray(); } }
'@
function Windows($root) { [Win]::Of([uint32[]]@(Ours $root | ForEach-Object ProcessId)) }
function Shot($name) {
    if (-not $Shots) { return }
    try {
        Add-Type -AssemblyName System.Windows.Forms, System.Drawing
        $b = [Windows.Forms.Screen]::PrimaryScreen.Bounds; $i = New-Object Drawing.Bitmap $b.Width, $b.Height
        [Drawing.Graphics]::FromImage($i).CopyFromScreen($b.Location, [Drawing.Point]::Empty, $b.Size); $i.Save((Join-Path $Shots "$name.png"))
    } catch { Write-Host "  (no screenshot: $($_.Exception.Message))" }
}
function Install { $p = Start-Process $setup.FullName '/VERYSILENT /SUPPRESSMSGBOXES /NORESTART /TASKS=desktopicon' -PassThru -Wait; Ok "the installer finished (code $($p.ExitCode))" ($p.ExitCode -eq 0) }
function Uninstall {
    Start-Process "$app\unins000.exe" '/VERYSILENT /SUPPRESSMSGBOXES /NORESTART' -Wait
    $null = Wait 'uninstall removed the program, its shortcuts and its entry' 60 { -not (Test-Path $app) -and -not (Test-Path $uninstallKey) -and -not ($links | Where-Object { Test-Path $_ }) }
    Ok 'uninstall kept the user''s data' (Test-Path "$data\equal_companion.db")
}
function Open($root) {
    Remove-Item "$data\*.err.log" -ErrorAction SilentlyContinue
    Start-Process "$root\Slipstream.exe"
    $script:url = Wait 'the service answers' 150 {
        $port = (Get-Content "$data\app.json" -Raw | ConvertFrom-Json).port
        if ((Invoke-RestMethod "http://127.0.0.1:$port/health" -TimeoutSec 3).ok) { "http://127.0.0.1:$port" } }
    $read = "import sys, pathlib; sys.path.insert(0, sys.argv[1]); import authkey; print(authkey.read(pathlib.Path(sys.argv[2])))"
    $script:token = (& "$root\runtime\python\python.exe" -I -c $read "$root\backend\app" $data).Trim()
    $s = Wait 'the service is the one from this folder' 30 { $d = Api GET '/desktop'; if ($d.installed -and $d.shell) { $d } }
    Ok "it says version $version" ($s.version -eq $version)
    Ok "its data is in the user's folder" ($s.data_dir -eq $data)
    $null = Wait 'the main window is open' 60 { (Windows $root) -contains 'shown:Slipstream' }
    $null = Wait 'the tray icon is there' 60 { (Windows $root) -match 'Slipstream tray' }
}
function Quit($root) {
    Start-Process "$root\Slipstream.exe" '--quit' -Wait
    $null = Wait 'quitting leaves nothing running' 20 { -not (Ours $root) }
}

try {
    Write-Host "`n== Install $version"
    Ok 'the checksums match' (-not (Get-Content "$Dir\SHA256SUMS.txt" | Where-Object { $h, $n = $_ -split '\s+', 2; (Get-FileHash "$Dir\$n" -Algorithm SHA256).Hash -ne $h }))
    Install
    $exe = (Get-Item "$app\Slipstream.exe").VersionInfo
    Ok 'Slipstream.exe has its name, version and publisher' ($exe.ProductName -eq 'Slipstream' -and $exe.FileVersion -eq "$version.0" -and $exe.CompanyName -eq 'mugenkyou')
    Ok 'Start menu and Desktop shortcuts' (-not ($links | Where-Object { -not (Test-Path $_) }))
    $entry = Get-ItemProperty $uninstallKey
    Ok 'Windows lists it under Installed apps' ($entry.DisplayName -eq 'Slipstream' -and $entry.DisplayVersion -eq $version -and $entry.Publisher -eq 'mugenkyou')
    Ok 'no user data in the program folder' (-not (Get-ChildItem $app -Recurse -File -Include '.env', 'token', '*.db'))

    Write-Host "`n== First start"
    Open $app
    Ok 'setup has not been done yet' (-not (Api GET '/desktop').onboarded)
    $page = Invoke-WebRequest "$url/app2/?token=$token" -UseBasicParsing
    $script = [regex]::Match($page.Content, 'assets/index-[\w-]+\.js').Value
    Ok 'the real web app is served' ($script -and (Invoke-WebRequest "$url/app2/$script" -UseBasicParsing).StatusCode -eq 200)
    $refused = try { Invoke-RestMethod "$url/api/v1/profile" -TimeoutSec 10; $false } catch { [int]$_.Exception.Response.StatusCode -eq 401 }
    Ok 'a request without the access token is refused' $refused
    Start-Sleep 6; Shot 'first-start'
    $null = Api PUT '/profile' @{ name = 'Release Check' }
    $ui = Api PUT '/ui' @{ nickname = 'Jarvis' }
    Ok 'settings are saved and message approval is on' ($ui.nickname -eq 'Jarvis' -and $ui.approve_messages)
    $task = Api POST '/tasks' @{ instruction = 'hello'; source = 'text' }
    Ok "a request is answered: $($task.result.spoken)" ($task.result.spoken)
    $key = Api PUT '/keys' @{ name = 'OPENAI_API_KEY'; value = 'sk-not-a-real-key-000000000000' }
    Ok "a wrong AI key is checked and refused: $($key.message)" (-not $key.ok)
    $log = Get-Content "$data\slipstream_app.err.log" -Raw -ErrorAction SilentlyContinue
    Ok 'no missing module or crash in the log' ($log -notmatch 'ModuleNotFoundError|ImportError|Traceback')

    if ($Full) {
        Write-Host "`n== Voice and PC control"
        $null = Api POST '/speech/engines/whisper/install' @{}
        $null = Wait 'the speech engine installed from inside the app' 900 {
            $e = Api GET '/speech/engines'
            if ($e.job.error) { Write-Host "  $($e.job.error)" }
            ($e.engines | Where-Object id -eq 'whisper').state -eq 'installed' }
        $null = Api PUT '/ui' @{ stt_engine = 'whisper' }
        $said = & "$env:SystemRoot\System32\curl.exe" -s -m 120 -H "X-Equal-Token: $token" -F "audio=@$app\desktop\voice\selftest.flac" "$url/api/v1/voice/transcribe"
        Ok "speech becomes text: $said" ($said -match 'calculator')
        $null = Wait 'PC control is ready' 420 { (Api GET '/desktop').pc_control -eq 'ready' }
        $before = @(Get-Process notepad -ErrorAction SilentlyContinue).Count
        $task = Api POST '/tasks' @{ instruction = 'open notepad'; source = 'text' }
        $null = Wait "it opened Notepad: $($task.result.spoken)" 30 { @(Get-Process notepad -ErrorAction SilentlyContinue).Count -gt $before }
        Shot 'notepad'
    }

    Write-Host "`n== Upgrade while it is running"
    Install
    Ok 'the running copy was closed' (-not (Ours $app))
    Open $app
    Ok 'settings and profile survived' ((Api GET '/ui').nickname -eq 'Jarvis' -and (Api GET '/profile').name -eq 'Release Check')
    Quit $app

    Write-Host "`n== Uninstall, then install again"
    Uninstall
    Install
    Open $app
    Ok 'settings and profile are still there' ((Api GET '/ui').nickname -eq 'Jarvis' -and (Api GET '/profile').name -eq 'Release Check')
    Quit $app
    Uninstall

    Write-Host "`n== Portable copy, marked as downloaded"
    if (Test-Path $to) { Remove-Item $to -Recurse -Force }
    New-Item -ItemType Directory $to | Out-Null
    & "$env:SystemRoot\System32\tar.exe" -x -f $zip.FullName -C $to
    $portable = Join-Path $to 'Slipstream'
    Get-ChildItem $portable -Recurse -File -Include '*.dll', '*.exe', '*.pyd', '*.py', '*.pyw' | ForEach-Object { Set-Content -LiteralPath $_.FullName -Stream Zone.Identifier -Value "[ZoneTransfer]`r`nZoneId=3" }
    Remove-Item "$portable\Slipstream.exe:Zone.Identifier"      # what "Run anyway" on the SmartScreen question comes down to
    Open $portable
    Shot 'portable'
    Quit $portable
    Remove-Item $to -Recurse -Force
    Write-Host "`nAll checks passed for Slipstream $version."
} catch {
    Shot 'failure'
    Write-Host "`n$($_.Exception.Message)" -ForegroundColor Red
    foreach ($f in 'app.log', 'slipstream_app.err.log') { if (Test-Path "$data\$f") { Write-Host "--- $f"; Get-Content "$data\$f" -Tail 40 } }
    exit 1
} finally {
    foreach ($root in $app, $to) {
        if (Test-Path "$root\Slipstream.exe") { Start-Process "$root\Slipstream.exe" '--quit' -Wait }
        Ours $root | ForEach-Object { Stop-Process -Id $_.ProcessId -Force -ErrorAction SilentlyContinue }
    }
    if (Test-Path "$app\unins000.exe") { Start-Process "$app\unins000.exe" '/VERYSILENT /SUPPRESSMSGBOXES /NORESTART' -Wait }
    foreach ($f in $data, $to) { if (Test-Path $f) { Remove-Item $f -Recurse -Force -ErrorAction SilentlyContinue } }
}
