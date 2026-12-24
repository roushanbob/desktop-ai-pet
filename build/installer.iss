; Inno Setup Script — All-in-One Windows Installer for DesktopPetAI
; Packages PyInstaller --onedir output (including Python, PySide6, assets & sound effects)
; Installs per-user (no Admin UAC required) and launches the First-Time Setup Wizard automatically after install.

#define MyAppName "DesktopPetAI"
#define MyAppVersion "3.3.0"
#define MyAppPublisher "DesktopPetAI"
#define MyAppExeName "DesktopPetAI.exe"

[Setup]
AppId={{8E2C7F4A-5B1D-4C93-9E41-7A6B2D90E1F2}
AppName={#MyAppName}
AppVersion={#MyAppVersion}
AppPublisher={#MyAppPublisher}
DefaultDirName={localappdata}\{#MyAppName}
DefaultGroupName={#MyAppName}
PrivilegesRequired=lowest
AllowNoIcons=yes
OutputDir=..\dist
OutputBaseFilename=DesktopPetAI-Setup
SetupIconFile=..\assets\icon.ico
UninstallDisplayIcon={app}\{#MyAppExeName}
Compression=lzma2/fast
SolidCompression=yes
WizardStyle=modern
ArchitecturesAllowed=x64compatible
ArchitecturesInstallIn64BitMode=x64compatible

[Languages]
Name: "english"; MessagesFile: "compiler:Default.isl"

[Tasks]
Name: "desktopicon"; Description: "{cm:CreateDesktopIcon}"; GroupDescription: "{cm:AdditionalIcons}"

[Files]
Source: "..\dist\DesktopPetAI\*"; DestDir: "{app}"; Flags: ignoreversion recursesubdirs createallsubdirs

[Icons]
Name: "{group}\{#MyAppName}"; Filename: "{app}\{#MyAppExeName}"
Name: "{group}\{cm:UninstallProgram,{#MyAppName}}"; Filename: "{uninstallexe}"
Name: "{autodesktop}\{#MyAppName}"; Filename: "{app}\{#MyAppExeName}"; Tasks: desktopicon

[Run]
Filename: "{app}\{#MyAppExeName}"; Description: "Launch {#MyAppName} and open First-Time Setup"; Flags: nowait postinstall skipifsilent

[Messages]
ConfirmUninstall=Remove %1 and permanently delete this Windows user's shared DesktopPetAI data, including the saved API key, notes, reminders, imported skins and downloaded models? Quit the pet first.

[Code]
procedure CurUninstallStepChanged(CurUninstallStep: TUninstallStep);
var
  ResultCode: Integer;
  Explanation: String;
begin
  if CurUninstallStep = usUninstall then
  begin
    { Close any running DesktopPetAI instance so locked files and brain.db can be removed cleanly }
    Exec(ExpandConstant('{sys}\taskkill.exe'), '/F /IM DesktopPetAI.exe',
         '', SW_HIDE, ewWaitUntilTerminated, ResultCode);
    Sleep(300);
    repeat
      ResultCode := -1;
      if Exec(ExpandConstant('{app}\DesktopPetAI.exe'), '--uninstall-cleanup',
              ExpandConstant('{app}'), SW_HIDE, ewWaitUntilTerminated, ResultCode) then
      begin
        if ResultCode = 0 then
          Exit;
      end;
      if ResultCode = 2 then
        Explanation := 'Quit DesktopPetAI from the system tray, then retry.'
      else
        Explanation := 'Could not clear all DesktopPetAI data. Close open files or repair the installation before retrying.';
      if SuppressibleMsgBox(Explanation, mbError, MB_RETRYCANCEL, IDCANCEL) <> IDRETRY then
        Abort;
    until False;
  end;
end;
