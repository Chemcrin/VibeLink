@echo off
setlocal
cd /d "%~dp0"
if not exist ".venv\Scripts\python.exe" (
  py -3.11 -m venv .venv
  if errorlevel 1 goto failed
)
".venv\Scripts\python.exe" -m pip install -r pc\requirements.txt
if errorlevel 1 goto failed
".venv\Scripts\python.exe" -X utf8 pc\setup_models.py %*
if errorlevel 1 goto failed
call start.cmd
exit /b
:failed
echo Setup failed. See README.md.
pause
exit /b 1
