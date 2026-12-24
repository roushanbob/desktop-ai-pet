@echo off
setlocal
cd /d "%~dp0" || exit /b 1
if not exist ".venv\Scripts\python.exe" (
  echo Missing environment. Use the installed Windows uninstaller or run setup first.
  pause
  exit /b 1
)
".venv\Scripts\python.exe" -m src.main --remove-local-data
if errorlevel 2 pause
