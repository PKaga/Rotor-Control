@echo off
cd /d "%~dp0"
if not exist .venv\Scripts\python.exe (
  py -3 -m venv .venv || python -m venv .venv
)
.venv\Scripts\python.exe -c "import PyQt5, serial" 2>nul || .venv\Scripts\python.exe -m pip install -r requirements.txt
if errorlevel 1 (
  echo Installation failed. Is Python 3 installed?
  pause
  exit /b 1
)
start "" .venv\Scripts\pythonw.exe main.py
