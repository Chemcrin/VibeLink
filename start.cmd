@echo off
setlocal
cd /d "%~dp0"
if exist ".venv\Scripts\python.exe" (
  ".venv\Scripts\python.exe" -B -X utf8 pc\launch.py
) else (
  py -3.11 -B -X utf8 pc\launch.py
)
if errorlevel 1 pause
