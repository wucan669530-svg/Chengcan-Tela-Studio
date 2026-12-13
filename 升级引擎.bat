@echo off
setlocal EnableExtensions
cd /d "%~dp0"
chcp 65001 >nul
set "PYTHONUTF8=1"
title Tela Studio - Engine Upgrade

if exist "%~dp0runtime\python\python.exe" (
    "%~dp0runtime\python\python.exe" "%~dp0app\engine_adapter.py" upgrade %*
    goto :done
)
where python >nul 2>&1
if not errorlevel 1 (
    python "%~dp0app\engine_adapter.py" upgrade %*
    goto :done
)
where py >nul 2>&1
if not errorlevel 1 (
    py -3 "%~dp0app\engine_adapter.py" upgrade %*
    goto :done
)

echo [Tela Studio] Python 3.10+ not found.
if not "%TELA_STUDIO_NO_PAUSE%"=="1" pause
exit /b 1

:done
if not "%TELA_STUDIO_NO_PAUSE%"=="1" pause
exit /b %errorlevel%
