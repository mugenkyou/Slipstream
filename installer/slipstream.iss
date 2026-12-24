; Per-user installer: no administrator rights. Built by installer\build.ps1.
; The app lives in %LOCALAPPDATA%\Programs\Slipstream; the user's keys, memory and settings in %LOCALAPPDATA%\Slipstream,
; which an upgrade never touches and an uninstall removes only if the user says so.
; Slipstream's own updater (backend\app\updates.py) runs it with /SILENT /RELAUNCH=1. An upgrade that fails or is cancelled
; puts the old program back.
#ifndef AppVersion
  #define AppVersion "0.0.0"
#endif
; /DTestBuild: a second, separate Slipstream for trying install and update on a PC that has the real one. Never published.
#ifdef TestBuild
  #define AppName "Slipstream Update Test"
  #define AppGuid "{{0B1E7C52-6B0D-4C0B-9A35-7D1F0E2C9A11}"
  #define Pack "none"
#else
  #define AppName "Slipstream"
  #define AppGuid "{{6E0B5C1E-3A6B-4C55-9D2F-5B7A1C9E4F21}"
  #define Pack "lzma2"
#endif
#define RunKey "Software\Microsoft\Windows\CurrentVersion\Run"
#define ApprovedKey "Software\Microsoft\Windows\CurrentVersion\Explorer\StartupApproved\Run"

[Setup]
AppId={#AppGuid}
AppName={#AppName}
AppVersion={#AppVersion}
AppPublisher=mugenkyou
AppPublisherURL=https://github.com/mugenkyou/Slipstream
AppSupportURL=https://github.com/mugenkyou/Slipstream/issues
AppUpdatesURL=https://github.com/mugenkyou/Slipstream/releases
VersionInfoVersion={#AppVersion}
VersionInfoProductName=Slipstream
VersionInfoDescription=Slipstream Setup
DefaultDirName={localappdata}\Programs\{#AppName}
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
UninstallDisplayName={#AppName}
Compression={#Pack}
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
Name: "{autoprograms}\{#AppName}"; Filename: "{app}\Slipstream.exe"; AppUserModelID: "mugenkyou.Slipstream"
Name: "{autodesktop}\{#AppName}"; Filename: "{app}\Slipstream.exe"; AppUserModelID: "mugenkyou.Slipstream"; Tasks: desktopicon

[Registry]
Root: HKCU; Subkey: "{#RunKey}"; ValueType: string; ValueName: "Slipstream"; ValueData: """{app}\Slipstream.exe"" --background"; Tasks: startup

[Run]
Filename: "{app}\Slipstream.exe"; Description: "Open Slipstream"; Flags: nowait postinstall skipifsilent

[UninstallDelete]
Type: filesandordirs; Name: "{app}\previous"
Type: filesandordirs; Name: "{app}\trash"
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
  Result := not FileExists(ExpandConstant('{localappdata}\Programs\{#AppName}\Slipstream.exe'));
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

{ The old program is moved aside, not deleted, until the new one is complete. An error raised in CurStepChanged would not stop
  Setup, so the moving is done in PrepareToInstall, which can. }
var Replacing: Boolean;

procedure MoveProgram(FromDir, ToDir: String);
var names: TArrayOfString; i, tries: Integer;
begin
  names := ['backend', 'desktop', 'web', 'runtime'];
  ForceDirectories(ToDir);
  for i := 0 to GetArrayLength(names) - 1 do
    if DirExists(FromDir + '\' + names[i]) then
    begin
      DelTree(ToDir + '\' + names[i], True, True, True);
      { a process that is just ending, or an antivirus scan, can hold a file for a moment }
      tries := 0;
      while not RenameFile(FromDir + '\' + names[i], ToDir + '\' + names[i]) and (tries < 40) do
      begin
        tries := tries + 1;
        Sleep(500);
      end;
      if tries = 40 then
        RaiseException('A program file is still in use: ' + FromDir + '\' + names[i]);
    end;
end;

function Complete(Dir: String): Boolean;
begin
  Result := FileExists(Dir + '\runtime\python\pythonw.exe') and FileExists(Dir + '\desktop\launch_slipstream.pyw') and
    FileExists(Dir + '\backend\app\main.py') and FileExists(Dir + '\web\dist\index.html');
end;

procedure MoveOldAside;
var app: String;
begin
  app := ExpandConstant('{app}');
  DelTree(app + '\trash', True, True, True);
  { an incomplete program is not worth keeping; "previous" may then hold the last good one: a power cut }
  if Complete(app) and not DirExists(app + '\previous') then
  begin
    Replacing := True;
    MoveProgram(app, app + '\previous');
  end
  else
    Replacing := DirExists(app + '\previous');
end;

procedure CurStepChanged(Step: TSetupStep);
var app: String;
begin
  app := ExpandConstant('{app}');
  if (Step <> ssPostInstall) or not Replacing or not Complete(app) then
    exit;                                    { not complete: DeinitializeSetup puts the old one back }
  Replacing := False;
  { renamed first: "previous" must exist only when an install did not finish, even if a file in it cannot be deleted }
  if RenameFile(app + '\previous', app + '\trash') then
    DelTree(app + '\trash', True, True, True)
  else
    DelTree(app + '\previous', True, True, True);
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
  if Result = '' then
  try
    MoveOldAside;
  except
    Result := GetExceptionMessage;
  end;
end;

procedure DeinitializeSetup;
var app: String; code: Integer;
begin
  app := ExpandConstant('{localappdata}\Programs\{#AppName}');
  if Replacing then
  begin
    Log('Not finished: putting the previous version back.');
    MoveProgram(app + '\previous', app);
    DelTree(app + '\previous', True, True, True);
  end;
  if ExpandConstant('{param:RELAUNCH|0}') = '1' then
    Exec(app + '\Slipstream.exe', '', '', SW_SHOWNORMAL, ewNoWait, code);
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
#ifndef TestBuild
  data := ExpandConstant('{localappdata}\Slipstream');
  if (Step = usPostUninstall) and DirExists(data) and not UninstallSilent then
    if MsgBox('Also delete your Slipstream data: API keys, memory, history and settings?' + #13#10 + #13#10 + data + #13#10 + #13#10 +
              'Choose No to keep it for a later install.', mbConfirmation, MB_YESNO or MB_DEFBUTTON2) = IDYES then
      DelTree(data, True, True, True);
#endif
end;
