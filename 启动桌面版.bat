@echo off
setlocal EnableExtensions
cd /d "%~dp0"
set "TELA_STUDIO_ROOT=%~dp0"
set "PYTHONUTF8=1"
set "PATH=%~dp0tools\ffmpeg\bin;%~dp0engine\tela\bin;%PATH%"

if exist "%~dp0dist\ChengcanTelaStudio\ChengcanTelaStudio.exe" (
    start "" "%~dp0dist\ChengcanTelaStudio\ChengcanTelaStudio.exe" %*
    exit /b 0
)

if exist "%~dp0runtime\python\pythonw.exe" (
    start "" "%~dp0runtime\python\pythonw.exe" "%~dp0app\desktop.py" %*
    exit /b 0
)
where pythonw >nul 2>&1
if not errorlevel 1 (
    start "" pythonw "%~dp0app\desktop.py" %*
    exit /b 0
)
where python >nul 2>&1
if not errorlevel 1 (
    python "%~dp0app\desktop.py" %*
    exit /b %errorlevel%
)
echo [Chengcan Tela Studio] Python 3.10+ or built ChengcanTelaStudio.exe not found.
if not "%TELA_STUDIO_NO_PAUSE%"=="1" pause
exit /b 1
