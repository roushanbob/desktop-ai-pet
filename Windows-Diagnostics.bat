@echo off
setlocal
cd /d "%~dp0" || exit /b 1
set "PY=.venv\Scripts\python.exe"
if not exist "%PY%" goto setup
set "RESULT=0"
"%PY%" -m pip check
if errorlevel 1 set "RESULT=1"
"%PY%" -m src.device_check
if errorlevel 1 set "RESULT=1"
"%PY%" -m pytest -q -rs tests
if errorlevel 1 set "RESULT=1"
if "%RESULT%"=="1" echo Review FAIL or error messages above.
pause
exit /b %RESULT%
:setup
echo Run Setup-and-Check.bat first.
pause
exit /b 1
