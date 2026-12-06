@echo off
rem Run the voice-agent safety auditor on Windows and open the dashboard.
rem   start.bat                    -> benchmark (100,000 synthetic calls)
rem   start.bat calls.jsonl        -> audit a recorded-calls file
setlocal
cd /d "%~dp0"
chcp 65001 >nul

where python >nul 2>nul
if errorlevel 1 (
    echo Python was not found. Install Python 3.11 or newer and try again.
    pause
    exit /b 1
)

if "%~1"=="" (
    python -m src.main
    set "DASHBOARD=out\dashboard.html"
) else (
    python -m src.main --input "%~1" --out out\recorded
    set "DASHBOARD=out\recorded\dashboard.html"
)
if errorlevel 1 (
    echo.
    echo The run failed. See the message above.
    pause
    exit /b 1
)

echo.
echo Opening %DASHBOARD%
start "" "%DASHBOARD%"
pause
