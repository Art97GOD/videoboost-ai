@echo off
chcp 65001 >nul
title VideoBoost AI - fix Real-ESRGAN
cd /d "%~dp0"

set "QUIET="
if /i "%~1"=="-quiet" set "QUIET=1"

set "DEST=%~dp0bin\realesrgan"
set "ZIP=%TEMP%\videoboost_esrgan.zip"
set "URL=https://github.com/xinntao/Real-ESRGAN/releases/download/v0.2.5.0/realesrgan-ncnn-vulkan-20220424-windows.zip"

echo.
echo ================================================================
echo   VideoBoost AI - FIX Real-ESRGAN
echo   Downloads and installs the AI upscaler (~200 MB)
echo ================================================================
echo.

if not exist "%~dp0bin" mkdir "%~dp0bin"
if exist "%DEST%" rmdir /s /q "%DEST%"
mkdir "%DEST%"

echo Downloading Real-ESRGAN...
curl.exe -L --fail --retry 3 -o "%ZIP%" "%URL%"
if errorlevel 1 (
  echo DOWNLOAD FAILED. Check your internet connection.
  if not defined QUIET pause
  exit /b 1
)

echo Extracting...
tar.exe -xf "%ZIP%" -C "%DEST%"
if errorlevel 1 (
  echo EXTRACT FAILED. Windows 10 or newer is required.
  if not defined QUIET pause
  exit /b 1
)
del "%ZIP%" >nul 2>&1

if exist "%DEST%\realesrgan-ncnn-vulkan.exe" (
  echo.
  echo FIX COMPLETE: Real-ESRGAN is installed.
) else (
  echo.
  echo FIX FAILED: executable not found.
)
echo.
if not defined QUIET pause
