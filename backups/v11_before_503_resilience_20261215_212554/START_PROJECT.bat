@echo off
setlocal EnableDelayedExpansion
cd /d "%~dp0"

set "NO_PAUSE=0"
set "CHECK_ONLY=0"
for %%A in (%*) do (
    if /I "%%~A"=="--nopause" set "NO_PAUSE=1"
    if /I "%%~A"=="--check-only" set "CHECK_ONLY=1"
)

echo ============================================================================
echo  Realtime-Vision Learn Fit for Human Resources (CSE-2261)
echo  Starting Website (No Antigravity or Code Editor Required)
echo ============================================================================
echo.

REM ---------------------------------------------------------------------------
REM 1. Ensure Python and .venv exist and work
REM ---------------------------------------------------------------------------
set "PY_CMD="
where python >nul 2>&1
if %errorlevel%==0 (
    python -c "import sys" >nul 2>&1
    if !errorlevel!==0 set "PY_CMD=python"
)
if "%PY_CMD%"=="" (
    where py >nul 2>&1
    if %errorlevel%==0 (
        py -3 -c "import sys" >nul 2>&1
        if !errorlevel!==0 set "PY_CMD=py -3"
    )
)

set "VENV_OK=0"
if exist ".venv\Scripts\python.exe" (
    ".venv\Scripts\python.exe" -c "import sys" >nul 2>&1
    if !errorlevel!==0 set "VENV_OK=1"
)

if "%VENV_OK%"=="0" (
    echo First-time setup or virtual environment repair needed...
    if "%PY_CMD%"=="" (
        echo [ERROR] Python is not installed or not added to PATH.
        echo Please install Python 3.11+ or 3.15 from https://www.python.org/downloads/
        echo Make sure to check "Add Python to PATH" during setup, then double-click START_PROJECT.bat again.
        if "%NO_PAUSE%"=="0" pause
        exit /b 1
    )
    if exist "PORTABLE_SETUP.bat" (
        call "%~dp0PORTABLE_SETUP.bat" --nopause
        if !errorlevel! neq 0 (
            echo [ERROR] Setup failed. Please run FIX_PROJECT.bat to view diagnostic details.
            if "%NO_PAUSE%"=="0" pause
            exit /b 1
        )
    ) else (
        echo [ERROR] PORTABLE_SETUP.bat is missing. Run FIX_PROJECT.bat or install.bat.
        if "%NO_PAUSE%"=="0" pause
        exit /b 1
    )
)

REM ---------------------------------------------------------------------------
REM 2. Check dependencies, .env config, SQLite database, and Flask readiness
REM ---------------------------------------------------------------------------
echo Checking packages, configuration, and SQLite database...
".venv\Scripts\python.exe" check_and_fix.py --prepare-only
if %errorlevel% neq 0 (
    echo.
    echo [ERROR] Pre-launch checks found a problem.
    echo Double-click FIX_PROJECT.bat for full diagnostics and safe auto-repair.
    if "%NO_PAUSE%"=="0" pause
    exit /b 1
)

if "%CHECK_ONLY%"=="1" (
    echo.
    echo [OK] START_PROJECT.bat preflight passed. Server start skipped because --check-only was passed.
    exit /b 0
)

echo.
echo ============================================================================
echo  Website is starting at: http://127.0.0.1:5000
echo  Your default web browser will open automatically in ~1 second.
echo  KEEP THIS WINDOW OPEN while presenting. Press Ctrl+C or close to stop.
echo ============================================================================
echo.

set "OPEN_BROWSER=1"
".venv\Scripts\python.exe" app.py

if %errorlevel% neq 0 (
    echo.
    echo [ERROR] The website stopped unexpectedly. Double-click FIX_PROJECT.bat to diagnose.
    if "%NO_PAUSE%"=="0" pause
    exit /b 1
)
exit /b 0
