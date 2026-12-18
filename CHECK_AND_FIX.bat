@echo off
setlocal EnableDelayedExpansion
cd /d "%~dp0"

set "NO_PAUSE=0"
set "EXTRA_ARGS="
for %%A in (%*) do (
    if /I "%%~A"=="--nopause" (
        set "NO_PAUSE=1"
    ) else (
        set "EXTRA_ARGS=!EXTRA_ARGS! %%~A"
    )
)

echo ============================================================================
echo  Realtime-Vision Learn Fit for Human Resources ^(CSE-2261^)
echo  One-Click Diagnostic ^& Safe Auto-Repair System
echo ============================================================================
echo.
echo Note: Existing database, history, .env, and API keys are always preserved.
echo       API keys are NEVER displayed in this window or diagnostic_report.txt.
echo.

call :find_python

set "VENV_REPAIRED=0"
set "VENV_OK=0"
if exist ".venv\Scripts\python.exe" (
    ".venv\Scripts\python.exe" -c "import sys, encodings, sqlite3" >nul 2>&1
    if !errorlevel!==0 set "VENV_OK=1"
)

if "%VENV_OK%"=="0" (
    if "%PY_CMD%"=="" (
        echo [FAIL] Python was not found or is not working on this Windows PC.
        echo.
        echo What to do:
        echo   1. Download Python 3.11+ or 3.15 from https://www.python.org/downloads/
        echo   2. During installation, check the box: "Add Python to PATH"
        echo   3. Re-open and double-click CHECK_AND_FIX.bat
        (
            echo ============================================================================
            echo  Realtime-Vision Learn Fit ^(CSE-2261^) - Diagnostic Report
            echo ============================================================================
            echo [FAIL] 1. Python Installation: Python executable was not found in PATH and .venv is missing/broken.
            echo        -^> What to do: Install Python 3.11+ or 3.15 from https://www.python.org/downloads/ with "Add Python to PATH" checked, then re-run CHECK_AND_FIX.bat.
        ) > diagnostic_report.txt
        echo Saved diagnostic report to diagnostic_report.txt
        if "%NO_PAUSE%"=="0" pause
        exit /b 1
    )

    echo [REPAIR] Virtual environment .venv is missing or incompatible with this computer.
    echo [BACKUP] Creating backup before repairing .venv...
    %PY_CMD% -c "import check_and_fix; from pathlib import Path; b = check_and_fix.create_repair_backup(Path('.'), 'auto_repair_venv'); print('Backup saved to:', b)"
    if %errorlevel% neq 0 (
        echo [WARN] Backup helper warning; continuing safely without deleting any files.
    )

    if exist ".venv" (
        echo [REPAIR] Removing stale .venv from another computer...
        rmdir /s /q ".venv"
    )

    echo [REPAIR] Creating virtual environment .venv...
    %PY_CMD% -m venv .venv
    if !errorlevel! neq 0 (
        echo [FAIL] Could not create virtual environment .venv.
        echo Check disk permissions or antivirus interference and try again.
        if "%NO_PAUSE%"=="0" pause
        exit /b 1
    )

    ".venv\Scripts\python.exe" -m pip --version >nul 2>&1
    if !errorlevel! neq 0 (
        ".venv\Scripts\python.exe" -m ensurepip --upgrade >nul 2>&1
    )

    echo [REPAIR] Installing required packages into .venv...
    ".venv\Scripts\python.exe" -m pip install -r requirements.txt
    set "VENV_REPAIRED=1"
)

if "%VENV_REPAIRED%"=="1" (
    set "EXTRA_ARGS=%EXTRA_ARGS% --venv-repaired"
)

echo Running full diagnostic checks...
echo.
".venv\Scripts\python.exe" check_and_fix.py %EXTRA_ARGS%
set "CHECK_EXIT=%errorlevel%"

echo.
if "%CHECK_EXIT%"=="0" (
    echo ============================================================================
    echo  FINISHED: System is healthy. You can now double-click run.bat.
    echo  Full report saved in: diagnostic_report.txt
    echo ============================================================================
) else (
    echo ============================================================================
    echo  FINISHED WITH ISSUES: Please check the [FAIL] items above or in
    echo  diagnostic_report.txt before starting the presentation.
    echo ============================================================================
)
echo.
if "%NO_PAUSE%"=="0" pause
exit /b %CHECK_EXIT%

:find_python
set "PY_CMD="
where py >nul 2>&1
if %errorlevel%==0 (
    py -3 -c "import sys, encodings" >nul 2>&1
    if !errorlevel!==0 (
        set "PY_CMD=py -3"
        exit /b 0
    )
)
if exist "%SystemRoot%\py.exe" (
    "%SystemRoot%\py.exe" -3 -c "import sys, encodings" >nul 2>&1
    if !errorlevel!==0 (
        set "PY_CMD="%SystemRoot%\py.exe" -3"
        exit /b 0
    )
)
where python >nul 2>&1
if %errorlevel%==0 (
    python -c "import sys, encodings" >nul 2>&1
    if !errorlevel!==0 (
        set "PY_CMD=python"
        exit /b 0
    )
)
for %%V in (315 314 313 312 311 310) do (
    if exist "%LocalAppData%\Programs\Python\Python%%V\python.exe" (
        "%LocalAppData%\Programs\Python\Python%%V\python.exe" -c "import sys, encodings" >nul 2>&1
        if !errorlevel!==0 (
            set "PY_CMD="%LocalAppData%\Programs\Python\Python%%V\python.exe""
            exit /b 0
        )
    )
    if exist "%ProgramFiles%\Python%%V\python.exe" (
        "%ProgramFiles%\Python%%V\python.exe" -c "import sys, encodings" >nul 2>&1
        if !errorlevel!==0 (
            set "PY_CMD="%ProgramFiles%\Python%%V\python.exe""
            exit /b 0
        )
    )
    if exist "C:\Python%%V\python.exe" (
        "C:\Python%%V\python.exe" -c "import sys, encodings" >nul 2>&1
        if !errorlevel!==0 (
            set "PY_CMD="C:\Python%%V\python.exe""
            exit /b 0
        )
    )
)
exit /b 1
