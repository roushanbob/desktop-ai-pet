@echo off
setlocal
cd /d "%~dp0" || exit /b 1
set "PY=.venv\Scripts\python.exe"
if not exist "%PY%" goto setup
"%PY%" -m src.device_check --quick
if errorlevel 1 goto setup
"%PY%" -m src.main
if errorlevel 1 goto failed
exit /b 0
:setup
echo Run Setup-and-Check.bat first.
:failed
pause
exit /b 1
