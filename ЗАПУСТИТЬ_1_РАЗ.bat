@echo off
chcp 65001 >nul
title VideoBoost AI - install (run once)
cd /d "%~dp0"
if not exist "%~dp0bin\realesrgan\realesrgan-ncnn-vulkan.exe" if exist "%~dp0FIX_ESRGAN.bat" call "%~dp0FIX_ESRGAN.bat" -quiet
echo.
echo ================================================================
echo   VideoBoost AI - INSTALL (RUN ONCE)
echo.
echo   This will install:
echo     - Python 3.12 (if missing)
echo     - Visual C++ Redistributable
echo     - FFmpeg, Real-ESRGAN, RIFE (~650 MB)
echo     - shortcuts on Desktop and Start Menu
echo     - the app will start automatically
echo.
echo   Internet connection is required.
echo   Administrator rights are NOT required.
echo ================================================================
echo.
powershell -NoProfile -ExecutionPolicy Bypass -File "%~dp0install_once.ps1" %*
if errorlevel 1 (
  echo.
  echo   INSTALL FAILED.
  echo   Check install_log.txt in this folder for details.
) else (
  echo.
  echo   INSTALL COMPLETE.
  echo   Open http://127.0.0.1:8000 if the browser did not open.
)
echo.
pause
