@echo off
REM start_live.bat — double-clickable launcher for the MSNR live web terminal.
REM Uses Python 3.14, which has a supported MetaTrader5 Windows wheel.
set "PY=%LOCALAPPDATA%\Programs\Python\Python314\python.exe"
if not exist "%PY%" (
    echo ERROR: expected interpreter not found: %PY%
    echo Install Python 3.14 and the bot dependencies before starting the terminal.
    pause
    exit /b 1
)
cd /d "%~dp0"
"%PY%" start_live.py %*
if errorlevel 1 pause
