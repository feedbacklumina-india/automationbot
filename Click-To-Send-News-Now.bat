@echo off
chcp 65001 >nul
title StockPulse - Send Market & Geopolitical News Now
cd /d "%~dp0"
echo ===================================================
echo   StockPulse - Fetching & Sending News to BULLS
echo ===================================================
echo.

powershell -NoProfile -Command "try { $r = Invoke-RestMethod -Uri 'http://localhost:3000/health' -TimeoutSec 3; if (-not $r.connected) { exit 2 } } catch { exit 1 }"
if %errorlevel% neq 0 (
    echo [!] WhatsApp service is NOT connected yet.
    echo     Please double-click "Click-To-Start-WhatsApp.bat" first and wait for "WhatsApp connected via Baileys".
    echo.
    pause
    exit /b 1
)

cd /d "%~dp0python-pipeline"
".venv\Scripts\python.exe" main.py
echo.
echo Done! Check your BULLS WhatsApp group.
pause
