@echo off
cd /d "%~dp0"
if not exist "%~dp0bin\realesrgan\realesrgan-ncnn-vulkan.exe" if exist "%~dp0FIX_ESRGAN.bat" call "%~dp0FIX_ESRGAN.bat" -quiet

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
  echo Python not found. Run the install .bat file first.
  pause
  exit /b 1
)

start "" http://127.0.0.1:8000
"%PY%" "%~dp0app.py"
pause
