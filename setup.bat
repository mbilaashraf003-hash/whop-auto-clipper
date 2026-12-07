@echo off
cd /d "%~dp0"
echo === Setting up Whop Clipping Automation ===
if not exist ".venv" (
    python -m venv .venv
)
call .venv\Scripts\activate.bat
python -m pip install --upgrade pip
pip install -r requirements.txt
if not exist ".env" (
    copy .env.example .env
    echo Created .env from .env.example
)
if not exist "assets\broll" mkdir assets\broll
if not exist "assets\watermarks" mkdir assets\watermarks
if not exist "credentials" mkdir credentials
if not exist "inbox\demo-podcast-campaign" mkdir inbox\demo-podcast-campaign
echo.
echo Setup complete! Run "run_once.bat" to test or "start_background_daemon.bat" for auto-schedule.
pause
