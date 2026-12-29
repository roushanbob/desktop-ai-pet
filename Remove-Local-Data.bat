@echo off
setlocal
cd /d "%~dp0" || exit /b 1
if not exist ".venv\Scripts\python.exe" (
  echo Missing environment. Use the installed Windows uninstaller or run setup first.
  pause
  exit /b 1
)
echo This deletes the shared DesktopPetAI profile, API key, memory and reminders.
choice /C YN /N /M "Remove local data? [Y/N] "
if errorlevel 2 exit /b 0
if not errorlevel 1 exit /b 1
".venv\Scripts\python.exe" -m src.main --remove-local-data
if errorlevel 2 pause
