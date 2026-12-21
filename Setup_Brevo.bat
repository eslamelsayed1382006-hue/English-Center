@echo off
cd /d "%~dp0"
where python >nul 2>nul
if errorlevel 1 (
 echo Install Python 3.10 or newer and add Python to PATH.
 pause
 exit /b 1
)
python Setup_Brevo.py
pause
