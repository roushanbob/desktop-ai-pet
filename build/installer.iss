; Inno Setup Script — All-in-One Windows Installer for DesktopPetAI
; Packages PyInstaller --onedir output (including Python, PySide6, faster-whisper + bundled tiny model, assets & sound effects)
; Installs per-user (no Admin UAC required) and launches the First-Time Setup Wizard automatically after install.

#define MyAppName "DesktopPetAI"
#define MyAppVersion "2.4.1"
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
