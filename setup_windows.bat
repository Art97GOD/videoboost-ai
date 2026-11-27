@echo off
chcp 65001 >nul
title VideoBoost AI - install tools
cd /d "%~dp0"
if not exist "%~dp0bin\realesrgan\realesrgan-ncnn-vulkan.exe" if exist "%~dp0FIX_ESRGAN.bat" call "%~dp0FIX_ESRGAN.bat" -quiet
echo.
echo Installing VideoBoost AI tools (~650 MB)...
powershell -NoProfile -ExecutionPolicy Bypass -File "%~dp0setup_windows.ps1"
if errorlevel 1 (
  echo.
  echo INSTALL FAILED. Check your internet connection.
) else (
  echo.
  echo DONE. Run start.bat to launch the app.
)
echo.
pause
