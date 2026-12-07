@echo off
cd /d "%~dp0"
call .venv\Scripts\activate.bat
python upload_gta_clips.py --platform tiktok --limit 1
echo.
echo Check your Buffer Queue (publish.buffer.com) — your clip was sent to TikTok + Instagram + YouTube!
pause
