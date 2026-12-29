Target amd64-unicode
!include "MUI2.nsh"
!include "x64.nsh"
!include "WinVer.nsh"
!define APP "DesktopPetAI"
!define UNKEY "Software\Microsoft\Windows\CurrentVersion\Uninstall\DesktopPetAI"
!define STARTUP "Software\Microsoft\Windows\CurrentVersion\Run"
Name "Desktop AI Pet ${VERSION}"
OutFile "..\dist\${OUTPUT}"
InstallDir "$LOCALAPPDATA\Programs\DesktopPetAI"
RequestExecutionLevel user
SetCompressor /SOLID lzma
SetCompressorDictSize 32
CRCCheck force
VIProductVersion "${VERSION}.0"
VIAddVersionKey "ProductName" "DesktopPetAI"
VIAddVersionKey "ProductVersion" "${VERSION}"
VIAddVersionKey "FileVersion" "${VERSION}.0"
VIAddVersionKey "FileDescription" "Desktop AI Pet x64 Setup"
VIAddVersionKey "LegalCopyright" "DesktopPetAI contributors"
!define MUI_ICON "..\assets\icon.ico"
!define MUI_UNICON "..\assets\icon.ico"
!define MUI_WELCOMEPAGE_TEXT "Install Desktop AI Pet for this Windows account. Quit the previous pet from the system tray first. Your settings will be preserved. You will need your own Gemini API key."
!insertmacro MUI_PAGE_WELCOME
!insertmacro MUI_PAGE_INSTFILES
!define MUI_FINISHPAGE_RUN "$INSTDIR\DesktopPetAI.exe"
!insertmacro MUI_PAGE_FINISH
!define MUI_UNCONFIRMPAGE_TEXT_TOP "Remove Desktop AI Pet? Your settings and history will be preserved."
!insertmacro MUI_UNPAGE_CONFIRM
!insertmacro MUI_UNPAGE_INSTFILES
!insertmacro MUI_LANGUAGE "English"

Function .onInit
  ${IfNot} ${RunningX64}
  ${OrIfNot} ${AtLeastWin10}
    MessageBox MB_ICONSTOP "Windows 10 or 11 x64 is required." /SD IDOK
    Abort
  ${EndIf}
  SetRegView 64
FunctionEnd

Section "Desktop AI Pet"
  SetOutPath "$INSTDIR"
  File /r /x smoke-error.txt "..\dist\DesktopPetAI\*"
  WriteUninstaller "$INSTDIR\Uninstall.exe"
  CreateShortcut "$SMPROGRAMS\Desktop AI Pet.lnk" "$INSTDIR\DesktopPetAI.exe"
  CreateShortcut "$DESKTOP\Desktop AI Pet.lnk" "$INSTDIR\DesktopPetAI.exe"
  WriteRegStr HKCU "${UNKEY}" "DisplayName" "Desktop AI Pet"
  WriteRegStr HKCU "${UNKEY}" "DisplayVersion" "${VERSION}"
  WriteRegStr HKCU "${UNKEY}" "DisplayIcon" "$INSTDIR\DesktopPetAI.exe"
  WriteRegStr HKCU "${UNKEY}" "InstallLocation" "$INSTDIR"
  WriteRegStr HKCU "${UNKEY}" "UninstallString" '"$INSTDIR\Uninstall.exe"'
  WriteRegDWORD HKCU "${UNKEY}" "NoModify" 1
  WriteRegDWORD HKCU "${UNKEY}" "NoRepair" 1
SectionEnd

Section "Uninstall"
  SetRegView 64
  ReadRegStr $0 HKCU "${STARTUP}" "DesktopPetAI"
  ${If} $0 == '"$INSTDIR\DesktopPetAI.exe"'
    DeleteRegValue HKCU "${STARTUP}" "DesktopPetAI"
  ${EndIf}
  DeleteRegKey HKCU "${UNKEY}"
  Delete "$SMPROGRAMS\Desktop AI Pet.lnk"
  Delete "$DESKTOP\Desktop AI Pet.lnk"
  !include "..\dist\remove.nsh"
  Delete "$INSTDIR\Uninstall.exe"
  RMDir "$INSTDIR"
SectionEnd
