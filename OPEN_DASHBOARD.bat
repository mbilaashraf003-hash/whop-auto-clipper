@echo off
cd /d "%~dp0"
if not exist ".venv\Scripts\python.exe" (
    echo Please wait for setup.bat to finish first!
    pause
    exit /b 1
)
call .venv\Scripts\activate.bat
python dashboard.py
pause
