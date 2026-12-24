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
"%PY%" -m pytest -q -rs tests/test_reliability.py tests/test_audio_quality.py tests/test_dictation23.py::test_keyboard_repeat tests/test_dictation23.py::test_unicode_events tests/test_pc_plus.py::test_audio
if errorlevel 1 set "RESULT=1"
if "%RESULT%"=="1" echo Review FAIL or error messages above.
pause
exit /b %RESULT%
:setup
echo Run Setup-and-Check.bat first.
pause
exit /b 1
