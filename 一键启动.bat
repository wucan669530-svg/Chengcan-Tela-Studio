@echo off
setlocal EnableExtensions
cd /d "%~dp0"
chcp 65001 >nul
set "PYTHONUTF8=1"
set "PATH=%~dp0tools\ffmpeg\bin;%~dp0engine\tela\bin;%PATH%"
title Tela Studio

if exist "%~dp0runtime\python\python.exe" (
    "%~dp0runtime\python\python.exe" "%~dp0app\server.py" %*
    goto :done
)
where python >nul 2>&1
if not errorlevel 1 (
    python "%~dp0app\server.py" %*
    goto :done
)
where py >nul 2>&1
if not errorlevel 1 (
    py -3 "%~dp0app\server.py" %*
    goto :done
)

echo [Tela Studio] Python 3.10+ not found in PATH or runtime\python\.
echo Please install Python 3.10+ or place Windows embeddable Python in runtime\python\.
if not "%TELA_STUDIO_NO_PAUSE%"=="1" pause
exit /b 1

:done
if errorlevel 1 (
    if not "%TELA_STUDIO_NO_PAUSE%"=="1" pause
    exit /b %errorlevel%
)
exit /b 0
