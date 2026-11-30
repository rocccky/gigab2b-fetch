@echo off
echo ========================================
echo   GigaB2B Web Platform
echo ========================================
echo.

set SCRIPT_DIR=%~dp0
set BACKEND_DIR=%SCRIPT_DIR%backend

REM Check Python
python --version >nul 2>&1
if errorlevel 1 (
    echo [ERROR] Python not found. Please install Python 3.8+
    pause
    exit /b 1
)

REM Install dependencies
echo [1/3] Checking dependencies...
python -m pip install -q flask flask-cors openpyxl requests APScheduler 2>nul

REM Start service
echo [2/3] Starting backend service...
echo [3/3] Opening browser...
echo.
echo ========================================
echo  Service: http://localhost:5000
echo  Frontend: http://localhost:5000/web/
echo ========================================
echo  Press Ctrl+C to stop
echo.

start http://localhost:5000/web/index.html
python "%BACKEND_DIR%\app.py"
