@echo off
setlocal
cd /d "%~dp0" || exit /b 1
set "PY=.venv\Scripts\python.exe"
if exist "%PY%" goto install
echo Creating a local Python 3.11 environment...
py -3.11 -m venv .venv
if errorlevel 1 goto failed
:install
echo Installing the project requirements and pytest in .venv...
"%PY%" -m pip install -r requirements.txt pytest
if errorlevel 1 goto failed
"%PY%" -m pip check
if errorlevel 1 goto failed
echo Checking audio, voice detection and keyboard handling...
"%PY%" -m pytest -q -rs tests/test_reliability.py tests/test_audio_quality.py tests/test_dictation23.py::test_keyboard_repeat
if errorlevel 1 goto failed
echo Checks passed. Start the pet with .venv\Scripts\python.exe -m src.main
pause
exit /b 0
:failed
echo Setup or checks failed. Review the message above and check Python 3.11 and internet access.
pause
exit /b 1
