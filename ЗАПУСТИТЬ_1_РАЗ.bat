@echo off
chcp 65001 >nul
title VideoBoost AI - установка за один запуск
cd /d "%~dp0"
echo.
echo ================================================================
echo   VideoBoost AI - УСТАНОВКА ЗА ОДИН ЗАПУСК
echo.
echo   Что будет установлено:
echo     - Python 3.12 (если его ещё нет)
echo     - Visual C++ Redistributable
echo     - FFmpeg, Real-ESRGAN, RIFE (модели нейросетей)
echo     - ярлыки на рабочем столе и в меню "Пуск"
echo     - сразу после установки откроется приложение
echo.
echo   Нужно только подключение к интернету (~650 МБ).
echo   Права администратора НЕ нужны.
echo ================================================================
echo.
powershell -NoProfile -ExecutionPolicy Bypass -File "%~dp0install_once.ps1"
if errorlevel 1 (
  echo.
  echo   УСТАНОВКА НЕ ЗАВЕРШЕНА.
  echo   Откройте install_log.txt в папке программы, чтобы увидеть причину.
) else (
  echo.
  echo   УСТАНОВКА ЗАВЕРШЕНА.
  echo   Приложение запускается автоматически: http://127.0.0.1:8000
  echo   Позже его можно открыть через ярлык "VideoBoost AI".
)
echo.
pause
