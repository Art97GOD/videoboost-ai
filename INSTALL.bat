@echo off
chcp 65001 >nul
title VideoBoost AI - install
cd /d "%~dp0"
if not exist "%~dp0bin\realesrgan\realesrgan-ncnn-vulkan.exe" if exist "%~dp0FIX_ESRGAN.bat" call "%~dp0FIX_ESRGAN.bat" -quiet
powershell -NoProfile -ExecutionPolicy Bypass -File "%~dp0install_once.ps1" %*
echo.
pause
