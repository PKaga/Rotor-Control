@echo off
cd /d "%~dp0"
if not exist .venv\Scripts\python.exe (
  echo Start run.bat once first.
  pause
  exit /b 1
)
.venv\Scripts\python.exe -m pip install pyinstaller
.venv\Scripts\python.exe -m PyInstaller --noconfirm --onefile --windowed --icon rotorcontrol\data\icon.ico --name RotorControl --add-data "rotorcontrol/data;rotorcontrol/data" --add-data "rotorcontrol/themes;rotorcontrol/themes" main.py
echo Result: dist\RotorControl\RotorControl.exe
pause
