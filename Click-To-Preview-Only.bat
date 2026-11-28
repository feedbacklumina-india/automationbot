@echo off
chcp 65001 >nul
title StockPulse - Preview News (Dry Run)
cd /d "%~dp0python-pipeline"
echo ===================================================
echo   StockPulse - Preview Only (Does NOT send)
echo ===================================================
echo.
".venv\Scripts\python.exe" main.py --dry-run --output "..\reports\preview.txt"
echo.
echo Preview also saved to reports\preview.txt
pause
