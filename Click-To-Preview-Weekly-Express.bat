@echo off
chcp 65001 >nul
title StockPulse - Preview The Weekly Express PDF
cd /d "%~dp0python-pipeline"
echo ===================================================
echo   Generating The Weekly Express (Sunday PDF Preview)
echo ===================================================
echo.
".venv\Scripts\python.exe" main.py --weekly --dry-run --output "..\reports\The_Weekly_Express_Preview.pdf"
if %errorlevel% equ 0 (
    echo.
    echo Opening PDF...
    start "" "..\reports\The_Weekly_Express_Preview.pdf"
)
pause
