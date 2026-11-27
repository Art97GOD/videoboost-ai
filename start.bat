@echo off
chcp 65001 >nul
cd /d "%~dp0"

set "PY="
if exist "%~dp0python_path.txt" set /p PY=<"%~dp0python_path.txt"
if not defined PY (
  for /f "delims=" %%P in ('where python 2^>nul') do (
    set "PY=%%P"
    goto :found
  )
)
:found
if not defined PY (
  echo Python не найден. Сначала запустите ЗАПУСТИТЬ_1_РАЗ.bat
  pause
  exit /b 1
)

start "" http://127.0.0.1:8000
"%PY%" "%~dp0app.py"
pause
