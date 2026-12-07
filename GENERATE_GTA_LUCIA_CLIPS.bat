@echo off
cd /d "%~dp0"
call .venv\Scripts\activate.bat
python gta_lucia_generator.py --count 5
echo.
echo Clips saved in: C:\Users\pc\Desktop\my-video\whop-clipper\output\gta-lucia\
pause
