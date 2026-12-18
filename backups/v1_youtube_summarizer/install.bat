@echo off
setlocal
cd /d "%~dp0"

echo ============================================================================
echo  Realtime-Vision Learn Fit for Human Resources (CSE-2261) - Installer
echo ============================================================================
echo.

set "PY_CMD="
where python >nul 2>&1
if %errorlevel%==0 (
    set "PY_CMD=python"
) else (
    where py >nul 2>&1
    if %errorlevel%==0 (
        set "PY_CMD=py -3"
    )
)

if "%PY_CMD%"=="" (
    echo [ERROR] Python was not found in PATH.
    echo Please install Python 3.11+ or 3.15 from https://www.python.org/downloads/
    echo Make sure to check "Add Python to PATH" during installation.
    pause
    exit /b 1
)

echo [1/4] Checking Python version...
%PY_CMD% --version
if %errorlevel% neq 0 (
    echo [ERROR] Failed to run Python.
    pause
    exit /b 1
)

if not exist ".venv\Scripts\python.exe" (
    echo [2/4] Creating virtual environment in .venv...
    %PY_CMD% -m venv .venv
    if %errorlevel% neq 0 (
        echo [ERROR] Could not create virtual environment.
        pause
        exit /b 1
    )
) else (
    echo [2/4] Virtual environment .venv already exists.
)

echo [3/4] Installing required packages...
".venv\Scripts\python.exe" -m pip install --upgrade pip
".venv\Scripts\python.exe" -m pip install -r requirements.txt
if %errorlevel% neq 0 (
    echo [ERROR] Package installation failed. Please check your internet connection and retry.
    pause
    exit /b 1
)

echo [4/4] Preparing portable data folder and .env template...
if not exist "data" mkdir "data"
if not exist ".env" (
    if exist ".env.example" (
        copy /Y ".env.example" ".env" >nul
        echo Created .env from .env.example (Demonstration Mode ready; Gemini API key is optional).
    )
)

echo.
echo ============================================================================
echo  Installation complete!
echo  Next step: Double-click run.bat to start the website.
echo ============================================================================
echo.
if "%~1" NEQ "--nopause" pause
exit /b 0
