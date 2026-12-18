@echo off
setlocal
cd /d "%~dp0"

echo ============================================================================
echo  Realtime-Vision Learn Fit for Human Resources (CSE-2261)
echo ============================================================================
echo.

if not exist ".venv\Scripts\python.exe" (
    echo Virtual environment not found. Running first-time setup...
    call "%~dp0install.bat" --nopause
    if %errorlevel% neq 0 (
        echo [ERROR] Setup failed. Please check the messages above.
        pause
        exit /b 1
    )
)

if not exist "data" mkdir "data"

echo Starting local web server at http://127.0.0.1:5000 ...
echo Your browser will open automatically. Keep this window open while using the app.
echo Press Ctrl+C in this window to stop the server.
echo.

set "OPEN_BROWSER=1"
".venv\Scripts\python.exe" app.py

if %errorlevel% neq 0 (
    echo.
    echo [ERROR] The application exited with an error.
    pause
)
exit /b 0
