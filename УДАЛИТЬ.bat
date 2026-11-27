@echo off
chcp 65001 >nul
title VideoBoost AI - удаление
cd /d "%~dp0"
echo.
echo ================================================================
echo   VideoBoost AI - УДАЛЕНИЕ
echo.
echo   Будут удалены: ярлыки, код приложения, инструменты из bin/,
echo   служебные файлы и журналы.
echo.
echo   По умолчанию папки videos/ и results/ с вашими видео
echo   НЕ удаляются — вам будет задан отдельный вопрос.
echo   Python и Visual C++ останутся в системе.
echo ================================================================
echo.
powershell -NoProfile -ExecutionPolicy Bypass -File "%~dp0uninstall.ps1"
echo.
pause
