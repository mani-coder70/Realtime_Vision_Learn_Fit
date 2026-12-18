@echo off
setlocal
cd /d "%~dp0"

REM Delegate to CHECK_AND_FIX.bat so both repair launchers stay identical and consistent.
if not exist "%~dp0CHECK_AND_FIX.bat" (
    echo [ERROR] CHECK_AND_FIX.bat was not found in %~dp0.
    pause
    exit /b 1
)

call "%~dp0CHECK_AND_FIX.bat" %*
exit /b %errorlevel%
