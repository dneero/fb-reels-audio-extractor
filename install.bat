@echo off
setlocal EnableExtensions
title Universal Web Media Extractor - Setup
cd /d "%~dp0"

echo ============================================================
echo    Universal Web Media Extractor - automated setup
echo ============================================================
echo.

set "PY="
py -3 -V >nul 2>&1 && set "PY=py -3"
if not defined PY (
    python -V >nul 2>&1 && set "PY=python"
)
if not defined PY (
    echo [ERROR] Python 3.10 or newer was not found.
    echo         Install it from https://www.python.org/downloads/windows/
    echo         and tick "Add python.exe to PATH", then run install.bat again.
    echo.
    pause
    exit /b 1
)

echo [1/6] Interpreter: %PY%
if not exist ".venv\Scripts\python.exe" (
    echo       Creating the virtual environment in .venv ...
    %PY% -m venv .venv
    if errorlevel 1 goto :fail
)

set "VPY=.venv\Scripts\python.exe"
"%VPY%" -c "import sys; raise SystemExit(0 if sys.version_info >= (3, 10) else 1)"
if errorlevel 1 (
    echo [ERROR] The virtual environment uses Python older than 3.10. Delete the .venv folder and retry.
    goto :fail
)

echo       Updating pip ...
"%VPY%" -m pip install --upgrade pip setuptools wheel
if errorlevel 1 goto :fail

echo [2/6] Installing core packages ^(Streamlit, Playwright, yt-dlp, pandas^) ...
"%VPY%" -m pip install -r requirements.txt
if errorlevel 1 goto :fail

echo [3/6] Downloading the Chromium browser for Playwright ...
"%VPY%" -m playwright install chromium
if errorlevel 1 goto :fail

echo [4/6] Installing FFmpeg ...
powershell -NoProfile -ExecutionPolicy Bypass -File "scripts\install_ffmpeg.ps1"
if errorlevel 1 (
    echo [WARN] FFmpeg could not be installed automatically.
    echo        Install it with: winget install Gyan.FFmpeg
    echo        The app can also install it later from the Settings tab.
)

echo [5/6] Optional local Whisper transcription
set "WHISPER="
set /p "WHISPER=      Install faster-whisper for offline transcription? [Y/n]: "
if /i not "%WHISPER%"=="n" (
    "%VPY%" -m pip install -r requirements-whisper.txt
    if errorlevel 1 (
        echo [WARN] faster-whisper could not be installed. Everything else works; transcription stays off.
    )
)

echo [6/6] Preparing data folders ...
if not exist "data" mkdir "data"
if not exist "data\logs" mkdir "data\logs"
if not exist "data\work" mkdir "data\work"
if not exist "data\models" mkdir "data\models"

echo.
echo ============================================================
echo    Setup complete.
echo    Start the app any time with run.bat
echo ============================================================
echo.
set "LAUNCH="
set /p "LAUNCH=      Launch Universal Web Media Extractor now? [Y/n]: "
if /i "%LAUNCH%"=="n" goto :end
start "" "run.bat"
:end
pause
exit /b 0

:fail
echo.
echo [ERROR] Setup failed. Fix the message above and run install.bat again.
echo         Tip: delete the .venv folder for a completely clean reinstall.
echo.
pause
exit /b 1
