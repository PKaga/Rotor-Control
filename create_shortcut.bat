@echo off
cd /d "%~dp0"
if not exist .venv\Scripts\pythonw.exe (
  echo Start run.bat once first.
  pause
  exit /b 1
)
powershell -NoProfile -Command "$s=(New-Object -ComObject WScript.Shell).CreateShortcut([Environment]::GetFolderPath('Desktop')+'\RotorControl.lnk'); $s.TargetPath='%~dp0.venv\Scripts\pythonw.exe'; $s.Arguments='main.py'; $s.WorkingDirectory='%~dp0'; $s.IconLocation='%~dp0rotorcontrol\data\icon.ico'; $s.Save()"
if errorlevel 1 (echo Could not create the shortcut.) else (echo Shortcut "RotorControl" created on the desktop.)
pause
