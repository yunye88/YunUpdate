@echo off
chcp 65001 >nul 2>&1
cd /d "%~dp0."
title 雲更新 · 一键安装
powershell -NoProfile -ExecutionPolicy Bypass -File "%~dp0install.ps1"
echo.
pause