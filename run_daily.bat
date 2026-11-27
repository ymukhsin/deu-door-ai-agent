@echo off
rem Daily DEU DOOR lecture sync. Task Scheduler entry point.
rem Every run appends one block to logs\agent.log, ending with exit=<code>.
rem Do not run this with pythonw: the log is the only record of what happened.
setlocal
cd /d "%~dp0"
if not exist "%~dp0logs" mkdir "%~dp0logs"
set "LOG=%~dp0logs\agent.log"
echo.>>"%LOG%"
echo ===== %DATE% %TIME% start =====>>"%LOG%"
"%~dp0venv\Scripts\python.exe" -X utf8 "%~dp0agent.py">>"%LOG%" 2>&1
set "RC=%ERRORLEVEL%"
echo ===== %DATE% %TIME% exit=%RC% =====>>"%LOG%"
exit /b %RC%
