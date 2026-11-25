@echo off
setlocal
cd /d "%~dp0"

if not exist "logs" mkdir "logs"

"%~dp0venv\Scripts\python.exe" "%~dp0daily_alert.py" --quiet >> "%~dp0logs\daily_alert.console.log" 2>&1
set "code=%errorlevel%"

endlocal & exit /b %code%
