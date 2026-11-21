@echo off
REM Double-click this file to start StockPot on Windows.
REM The first time, it creates a private Python environment (.venv) in this
REM folder and installs what StockPot needs. Later runs skip straight to starting.
cd /d "%~dp0"

if not exist ".venv\Scripts\python.exe" (
    echo Setting up StockPot for the first time. This takes about a minute...
    where py >nul 2>nul && (py -3 -m venv .venv) || (python -m venv .venv)
    if not exist ".venv\Scripts\python.exe" (
        echo.
        echo Python was not found. Install Python 3.10 or newer from python.org,
        echo tick "Add python.exe to PATH" in the installer, then try again.
        pause
        exit /b 1
    )
    ".venv\Scripts\python.exe" -m pip install --upgrade pip >nul
    ".venv\Scripts\python.exe" -m pip install -r requirements.txt
    if errorlevel 1 (
        echo.
        echo Installing the required packages failed. See the messages above.
        pause
        exit /b 1
    )
)

REM pythonw starts the app without leaving this black window open.
start "" ".venv\Scripts\pythonw.exe" main.py
