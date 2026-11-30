@echo off
echo ========================================
echo   Stop GigaB2B Web Service
echo ========================================
echo.

REM Find and kill process using port 5000
for /f "tokens=5" %%a in ('netstat -ano ^| findstr :5000') do (
    echo Stopping process PID: %%a
    taskkill /F /PID %%a >nul 2>&1
    if errorlevel 1 (
        echo [ERROR] Failed to stop process %%a
    ) else (
        echo [OK] Service stopped successfully
    )
)

echo.
pause
