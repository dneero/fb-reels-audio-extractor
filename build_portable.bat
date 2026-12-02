@echo off
setlocal EnableExtensions
title Build portable Universal Web Media Extractor
cd /d "%~dp0"

powershell -NoProfile -ExecutionPolicy Bypass -File "scripts\build_portable.ps1"
if errorlevel 1 (
    echo.
    echo [ERROR] The portable build failed. Read the messages above.
    pause
    exit /b 1
)

echo.
echo Portable build ready in:
echo   dist\Universal Web Media Extractor Portable
echo Copy that folder anywhere and run "Universal Web Media Extractor.exe".
pause
