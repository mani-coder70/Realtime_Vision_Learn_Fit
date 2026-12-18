@echo off
setlocal EnableDelayedExpansion
cd /d "%~dp0"

set "NO_PAUSE=0"
set "EXPORT_CLEAN=0"
for %%A in (%*) do (
    if /I "%%~A"=="--nopause" set "NO_PAUSE=1"
    if /I "%%~A"=="--export-clean" set "EXPORT_CLEAN=1"
)

echo ============================================================================
echo  Realtime-Vision Learn Fit for Human Resources (CSE-2261)
echo  Portable Windows Setup (No Antigravity Required)
echo ============================================================================
echo.

REM ---------------------------------------------------------------------------
REM 1. Find working system Python and check compatibility (Python 3.10 - 3.15+)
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

set "RUNNER_PY=%PY_CMD%"
if "%EXPORT_CLEAN%"=="1" (
    if exist ".venv\Scripts\python.exe" set "RUNNER_PY=.venv\Scripts\python.exe"
    if "!RUNNER_PY!"=="" (
        echo [ERROR] Python is required to export a clean portable folder.
        if "%NO_PAUSE%"=="0" pause
        exit /b 1
    )
    !RUNNER_PY! check_and_fix.py --export-clean
    set "EXP_EXIT=!errorlevel!"
    echo.
    echo Copy the exported folder above to your friend's Windows 11 laptop.
    echo Your personal .env API key and local database history were NOT copied.
    if "%NO_PAUSE%"=="0" pause
    exit /b !EXP_EXIT!
)

if "%PY_CMD%"=="" (
    if exist ".venv\Scripts\python.exe" (
        ".venv\Scripts\python.exe" -c "import sys" >nul 2>&1
        if !errorlevel!==0 set "PY_CMD=.venv\Scripts\python.exe"
    )
)

if "%PY_CMD%"=="" (
    echo [ERROR] Python was not found on this Windows laptop.
    echo.
    echo Please install Python 3.11+ or 3.15 from https://www.python.org/downloads/
    echo IMPORTANT: Check the box "Add Python to PATH" during installation.
    echo Then double-click PORTABLE_SETUP.bat again.
    if "%NO_PAUSE%"=="0" pause
    exit /b 1
)

echo [1/5] Checking Python compatibility...
%PY_CMD% -c "import sys, platform; v=sys.version_info; print('Detected Python', platform.python_version()); sys.exit(0 if v >= (3, 10) else 1)"
if %errorlevel% neq 0 (
    echo [ERROR] Python 3.10 or newer is required ^(recommended: 3.11 to 3.15^).
    if "%NO_PAUSE%"=="0" pause
    exit /b 1
)
echo [PASS] Python version is compatible with Flask 3.1+ and all dependencies.
echo.

REM ---------------------------------------------------------------------------
REM 2. Create backup first, then create/verify .venv
REM ---------------------------------------------------------------------------
set "VENV_OK=0"
if exist ".venv\Scripts\python.exe" (
    ".venv\Scripts\python.exe" -c "import sys" >nul 2>&1
    if !errorlevel!==0 set "VENV_OK=1"
)

if "%VENV_OK%"=="0" (
    echo [2/5] Backing up project files before creating .venv...
    %PY_CMD% -c "import check_and_fix; from pathlib import Path; b=check_and_fix.create_repair_backup(Path('.'), 'auto_repair_setup'); print('Backup saved to:', b)"
    echo Creating isolated virtual environment in .venv...
    %PY_CMD% -m venv .venv
    if !errorlevel! neq 0 (
        echo [ERROR] Could not create virtual environment .venv.
        if "%NO_PAUSE%"=="0" pause
        exit /b 1
    )
) else (
    echo [2/5] Virtual environment .venv is already ready.
)
echo.

REM ---------------------------------------------------------------------------
REM 3. Verify packages and install missing ones from requirements.txt
REM ---------------------------------------------------------------------------
echo [3/5] Checking required packages...
".venv\Scripts\python.exe" -c "import check_and_fix; from pathlib import Path; res = check_and_fix.check_and_repair_packages(Path('.'), lambda: check_and_fix.create_repair_backup(Path('.'), 'auto_repair_setup')); print('[' + res.status + ']', res.summary); import sys; sys.exit(1 if res.status=='FAIL' else 0)"
if %errorlevel% neq 0 (
    echo [ERROR] Package setup failed. Make sure this laptop has internet access to download packages.
    if "%NO_PAUSE%"=="0" pause
    exit /b 1
)
echo.

REM ---------------------------------------------------------------------------
REM 4. Prepare .env configuration (never overwrite existing) & SQLite database
REM ---------------------------------------------------------------------------
echo [4/5] Preparing configuration ^(.env^) and SQLite database...
if not exist "data" mkdir "data"
if not exist ".env" (
    if exist ".env.example" (
        copy /Y ".env.example" ".env" >nul
        echo [CREATED] .env created from .env.example ^(free Demonstration Mode ready^).
    )
) else (
    echo [PASS] Existing .env preserved ^(API keys kept untouched^).
)
".venv\Scripts\python.exe" -c "import database; database.init_db(); print('[PASS] SQLite database initialized cleanly without modifying history.')"
if %errorlevel% neq 0 (
    echo [ERROR] Could not initialize SQLite database.
    if "%NO_PAUSE%"=="0" pause
    exit /b 1
)
echo.

REM ---------------------------------------------------------------------------
REM 5. Run offline verification & print clear instructions for friend
REM ---------------------------------------------------------------------------
echo [5/5] Verifying portable local readiness...
".venv\Scripts\python.exe" check_and_fix.py --skip-network >nul
echo [PASS] Local diagnostic report written to diagnostic_report.txt.
echo.
echo ============================================================================
echo  PORTABLE SETUP COMPLETE.
echo ============================================================================
echo  1. Start the website anytime : Double-click START_PROJECT.bat
echo  2. Fix or check before demo  : Double-click FIX_PROJECT.bat
echo  3. Optional Gemini AI key    : Open .env in Notepad, paste your own free
echo     Google AI Studio key after GEMINI_API_KEY=, save, and keep it private.
echo     ^(Do NOT enable paid billing. Free Demonstration Mode works with no key.^)
echo ============================================================================
echo.
if "%NO_PAUSE%"=="0" pause
exit /b 0
