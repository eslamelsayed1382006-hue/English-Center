@echo off
cd /d "%~dp0"
where python >nul 2>nul
if errorlevel 1 (
  echo Install Python 3.10 or newer and add Python to PATH.
  pause
  exit /b 1
)
python -c "import fitz" >nul 2>nul
if errorlevel 1 (
  python -m pip install -r requirements.txt
  if errorlevel 1 echo PDF rendering unavailable. Install requirements manually. Other functions can still run.
)
echo Open http://127.0.0.1:8000 after the server starts.
python server.py
pause
