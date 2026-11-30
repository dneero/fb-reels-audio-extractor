@echo off
setlocal EnableExtensions
title Universal Web Media Extractor
cd /d "%~dp0"

if not exist ".venv\Scripts\python.exe" (
    echo No installation found - starting automated setup...
    call install.bat
)

if not exist ".venv\Scripts\python.exe" (
    echo [ERROR] Setup is incomplete. Run install.bat manually and try again.
    pause
    exit /b 1
)

echo Starting Universal Web Media Extractor on http://127.0.0.1:8501
echo Keep this window open while you use the app. Close it to stop the app.
echo.

".venv\Scripts\python.exe" -m streamlit run app.py --server.address 127.0.0.1 --server.port 8501 --browser.gatherUsageStats false

echo.
echo The app stopped. Press any key to close this window.
pause >nul
