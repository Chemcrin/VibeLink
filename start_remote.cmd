@echo off
setlocal
cd /d "%~dp0"
if not defined VIBELINK_RELAY_HOST goto missing
if not defined VIBELINK_TOKEN goto missing
set "VIBELINK_REMOTE=1"
call start.cmd
exit /b %errorlevel%
:missing
echo Set VIBELINK_RELAY_HOST and VIBELINK_TOKEN first. See README.md.
pause
exit /b 1
