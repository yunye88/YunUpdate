@echo off
chcp 65001 >nul 2>&1
cd /d "%~dp0."
title 雲更新 · 源码模式

echo.
echo   雲更新 · 从源码启动
echo   ──────────────────────────────────────
echo.

set "PY="
python -V >nul 2>nul
if not errorlevel 1 set "PY=python"
if not defined PY (
  py -V >nul 2>nul
  if not errorlevel 1 set "PY=py"
)

if not defined PY (
  echo   [!] 没有检测到可用的 Python，尝试用 winget 自动安装 3.13...
  where winget >nul 2>nul
  if errorlevel 1 (
    echo   [X] 这台机器没有 winget，请手动安装 Python 3.10 或更高版本
    echo       下载 https://www.python.org/downloads/
    echo       安装时务必勾选 "Add Python to PATH"
    echo.
    pause
    exit /b 1
  )
  winget install --id Python.Python.3.13 -e --silent --accept-package-agreements --accept-source-agreements
  if exist "%LOCALAPPDATA%\Programs\Python\Python313\python.exe" set "PY=%LOCALAPPDATA%\Programs\Python\Python313\python.exe"
  if not defined PY if exist "C:\Program Files\Python313\python.exe" set "PY=C:\Program Files\Python313\python.exe"
  if not defined PY if exist "%LOCALAPPDATA%\Programs\Python\Python312\python.exe" set "PY=%LOCALAPPDATA%\Programs\Python\Python312\python.exe"
)

if not defined PY (
  echo   [X] Python 装好了，但这个窗口还读不到 PATH。
  echo       关掉窗口重新双击本文件即可。
  echo.
  pause
  exit /b 1
)

echo   [*] Python: %PY%
%PY% -V

echo   [*] 安装依赖（清华源，首次约 1-2 分钟）...
%PY% -m pip install -r requirements.txt -i https://pypi.tuna.tsinghua.edu.cn/simple --quiet
if errorlevel 1 (
  echo   [!] 清华源不通，改用官方源重试...
  %PY% -m pip install -r requirements.txt --quiet
)

echo.
echo   [*] 启动中，窗口关闭即退出...
echo.
%PY% -m app.main

echo.
echo   程序已退出。
pause