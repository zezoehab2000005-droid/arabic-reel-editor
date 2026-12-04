@echo off
chcp 65001 >nul
title Locanda Reels setup
powershell -NoProfile -ExecutionPolicy Bypass -File "%~dp0setup_laptop.ps1" %*
echo.
pause
