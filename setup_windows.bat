@echo off
chcp 65001 >nul
echo Установка инструментов VideoBoost AI (скачивание ~600 МБ)...
powershell -NoProfile -ExecutionPolicy Bypass -File "%~dp0setup_windows.ps1"
if errorlevel 1 (
  echo.
  echo Ошибка установки. Проверьте интернет и запуск скрипта.
  pause
) else (
  echo.
  echo Установка завершена. Запустите start.bat
  pause
)
