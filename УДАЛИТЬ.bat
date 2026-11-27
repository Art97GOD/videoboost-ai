@echo off
chcp 65001 >nul
title VideoBoost AI - uninstall
cd /d "%~dp0"
echo.
echo ================================================================
echo   VideoBoost AI - UNINSTALL
echo.
echo   Removes: shortcuts, app files, bin folder, service files.
echo.
echo   Your videos/ and results/ folders are kept by default.
echo   Python and Visual C++ are NOT removed.
echo ================================================================
echo.
powershell -NoProfile -ExecutionPolicy Bypass -File "%~dp0uninstall.ps1" %*
echo.
pause
