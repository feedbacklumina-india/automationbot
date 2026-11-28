@echo off
chcp 65001 >nul
title StockPulse - Setup Windows Auto Schedule (9 AM - 7 PM)
setlocal enabledelayedexpansion
set "ROOT=%~dp0"
if "%ROOT:~-1%"=="\" set "ROOT=%ROOT:~0,-1%"

echo ===================================================
echo   Setting up Automatic Schedule (Windows Task Scheduler)
echo   Runs at: 9:00 AM, 11:00 AM, 1:00 PM, 3:00 PM, 5:00 PM, 7:00 PM
echo   (Requires your PC to be ON + Click-To-Start-WhatsApp running)
echo ===================================================
echo.

set "PY_CMD=%ROOT%\python-pipeline\.venv\Scripts\python.exe"
set "MAIN_PY=%ROOT%\python-pipeline\main.py"

for %%T in (09:00 11:00 13:00 15:00 17:00 19:00) do (
    set "TIME_VAL=%%T"
    set "TASK_SUFFIX=!TIME_VAL::=!"
    schtasks /Create /F /TN "StockPulse_!TASK_SUFFIX!" /SC DAILY /ST !TIME_VAL! /TR "cmd /c cd /d \"%ROOT%\python-pipeline\" && \"%PY_CMD%\" \"%MAIN_PY%\"" >nul
    if !errorlevel! equ 0 (
        echo   [+] Scheduled daily run at !TIME_VAL! ^(StockPulse_!TASK_SUFFIX!^)
    ) else (
        echo   [!] Failed to schedule !TIME_VAL!
    )
)

echo.
echo Done! You can view or remove these anytime in Windows Task Scheduler ^(StockPulse_*^).
pause
