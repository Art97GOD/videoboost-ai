@echo off
chcp 65001 >nul
title VideoBoost AI
cd /d "%~dp0"
set "PYTHONUTF8=1"
set "PYTHONIOENCODING=utf-8"

if not exist "%~dp0bin\realesrgan\realesrgan-ncnn-vulkan.exe" if exist "%~dp0FIX_ESRGAN.bat" call "%~dp0FIX_ESRGAN.bat" -quiet

set "PY="
if exist "%~dp0python_path.txt" set /p PY=<"%~dp0python_path.txt"

rem Prefer the official py launcher (it never hits the Microsoft Store stub).
if not defined PY (
  for /f "delims=" %%P in ('py -3 -c "import sys; print(sys.executable)" 2^>nul') do if not defined PY set "PY=%%P"
)
if not defined PY (
  for /f "delims=" %%P in ('where python 2^>nul') do if not defined PY set "PY=%%P"
)

if not defined PY (
  echo Python not found. Run INSTALL.bat or the one-time installer first.
  pause
  exit /b 1
)

echo Starting VideoBoost AI... The browser will open automatically.
"%PY%" "%~dp0app.py" --open
pause
