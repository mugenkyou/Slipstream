; Per-user installer: no administrator rights. Built by installer\build.ps1.
; The app lives in %LOCALAPPDATA%\Programs\Slipstream; the user's keys, memory and settings in %LOCALAPPDATA%\Slipstream,
; which an upgrade never touches and an uninstall removes only if the user says so.
#ifndef AppVersion
  #define AppVersion "0.0.0"
#endif
#define RunKey "Software\Microsoft\Windows\CurrentVersion\Run"
#define ApprovedKey "Software\Microsoft\Windows\CurrentVersion\Explorer\StartupApproved\Run"

[Setup]
AppId={{6E0B5C1E-3A6B-4C55-9D2F-5B7A1C9E4F21}
AppName=Slipstream
AppVersion={#AppVersion}
AppPublisher=mugenkyou
AppPublisherURL=https://github.com/mugenkyou/Slipstream
AppSupportURL=https://github.com/mugenkyou/Slipstream/issues
AppUpdatesURL=https://github.com/mugenkyou/Slipstream/releases
VersionInfoVersion={#AppVersion}
VersionInfoProductName=Slipstream
VersionInfoDescription=Slipstream Setup
DefaultDirName={localappdata}\Programs\Slipstream
; the folder is fixed: an upgrade clears its program folders, which must never be somebody's own files
DisableDirPage=yes
DisableProgramGroupPage=yes
PrivilegesRequired=lowest
ArchitecturesAllowed=x64compatible
ArchitecturesInstallIn64BitMode=x64compatible
MinVersion=10.0.17763
OutputDir=out
OutputBaseFilename=Slipstream-Setup-{#AppVersion}
SetupIconFile=..\desktop\assets\slipstream.ico
UninstallDisplayIcon={app}\Slipstream.exe
UninstallDisplayName=Slipstream
Compression=lzma2
SolidCompression=yes
WizardStyle=modern

[Tasks]
Name: "desktopicon"; Description: "Create a Desktop shortcut"
; only on a first install: an upgrade must never switch startup back on
Name: "startup"; Description: "Start Slipstream when I sign in to Windows (quietly, in the system tray)"; Flags: unchecked; Check: FirstInstall

[InstallDelete]
Type: filesandordirs; Name: "{app}\backend"
Type: filesandordirs; Name: "{app}\desktop"
Type: filesandordirs; Name: "{app}\web"
Type: filesandordirs; Name: "{app}\runtime"

[Files]
Source: "build\app\*"; DestDir: "{app}"; Flags: ignoreversion recursesubdirs createallsubdirs; Excludes: "__pycache__"

[Icons]
Name: "{autoprograms}\Slipstream"; Filename: "{app}\Slipstream.exe"; AppUserModelID: "mugenkyou.Slipstream"
Name: "{autodesktop}\Slipstream"; Filename: "{app}\Slipstream.exe"; AppUserModelID: "mugenkyou.Slipstream"; Tasks: desktopicon

[Registry]
Root: HKCU; Subkey: "{#RunKey}"; ValueType: string; ValueName: "Slipstream"; ValueData: """{app}\Slipstream.exe"" --background"; Tasks: startup

[Run]
Filename: "{app}\Slipstream.exe"; Description: "Open Slipstream"; Flags: nowait postinstall skipifsilent

[UninstallDelete]
Type: filesandordirs; Name: "{app}\backend"
Type: filesandordirs; Name: "{app}\desktop"
Type: filesandordirs; Name: "{app}\web"
Type: filesandordirs; Name: "{app}\runtime"
Type: dirifempty; Name: "{app}"

[Code]
const
  StillOpen = 'Slipstream is still running and could not be closed. Quit it from its tray icon, or restart the PC, then run this again.';
  WebView2Client = 'Microsoft\EdgeUpdate\Clients\{F3017226-FE2A-4295-8BDF-00C3A9A7E4C5}';

function FirstInstall: Boolean;
begin
  Result := not FileExists(ExpandConstant('{localappdata}\Programs\Slipstream\Slipstream.exe'));
end;

function HasWebView2: Boolean;
var v: String;
begin
  Result := (RegQueryStringValue(HKLM, 'SOFTWARE\WOW6432Node\' + WebView2Client, 'pv', v) or
             RegQueryStringValue(HKCU, 'Software\' + WebView2Client, 'pv', v)) and (v <> '') and (v <> '0.0.0.0');
end;

function QuitSlipstream: Boolean;
var code: Integer;
begin
  { a copy whose files are damaged cannot be asked, and must stay possible to repair or remove }
  Result := not FileExists(ExpandConstant('{app}\runtime\python\pythonw.exe')) or
    not Exec(ExpandConstant('{app}\Slipstream.exe'), '--quit', '', SW_HIDE, ewWaitUntilTerminated, code) or (code = 0);
end;

function PrepareToInstall(var NeedsRestart: Boolean): String;
var code: Integer;
begin
  Result := '';
  if not QuitSlipstream then
  begin
    Result := StillOpen;
    exit;
  end;
  if not HasWebView2 then
  try
    DownloadTemporaryFile('https://go.microsoft.com/fwlink/p/?LinkId=2124703', 'MicrosoftEdgeWebview2Setup.exe', '', nil);
    Exec(ExpandConstant('{tmp}\MicrosoftEdgeWebview2Setup.exe'), '/silent /install', '', SW_HIDE, ewWaitUntilTerminated, code);
    if not HasWebView2 then Result := 'The Microsoft Edge WebView2 Runtime could not be installed. Install it from microsoft.com and run this again.';
  except
    Result := 'Slipstream needs the Microsoft Edge WebView2 Runtime, and it could not be downloaded. Check your connection and run this again.';
  end;
end;

procedure CurUninstallStepChanged(Step: TUninstallStep);
var value, data: String;
begin
  if Step = usUninstall then
  begin
    if not QuitSlipstream then
    begin
      SuppressibleMsgBox(StillOpen, mbError, MB_OK, IDOK);
      Abort;
    end;
    { the startup entry, only if it is this installation's }
    if RegQueryStringValue(HKCU, '{#RunKey}', 'Slipstream', value) and (Pos(Lowercase(ExpandConstant('{app}')), Lowercase(value)) > 0) then
    begin
      RegDeleteValue(HKCU, '{#RunKey}', 'Slipstream');
      RegDeleteValue(HKCU, '{#ApprovedKey}', 'Slipstream');
    end;
  end;
  data := ExpandConstant('{localappdata}\Slipstream');
  if (Step = usPostUninstall) and DirExists(data) and not UninstallSilent then
    if MsgBox('Also delete your Slipstream data: API keys, memory, history and settings?' + #13#10 + #13#10 + data + #13#10 + #13#10 +
              'Choose No to keep it for a later install.', mbConfirmation, MB_YESNO or MB_DEFBUTTON2) = IDYES then
      DelTree(data, True, True, True);
end;
