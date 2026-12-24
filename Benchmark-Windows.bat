@echo off
setlocal
cd /d "%~dp0"
if exist ".venv\Scripts\python.exe" (
    ".venv\Scripts\python.exe" benchmark.py
) else (
    python benchmark.py
)
if errorlevel 1 echo Check Python 3.11 and install requirements.txt first.
pause
