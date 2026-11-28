@echo off
chcp 65001 >nul
title StockPulse - WhatsApp + Telegram Control
cd /d "%~dp0whatsapp-service"
echo ===================================================
echo   StockPulse WhatsApp Bridge + Telegram Controller
echo   Target Group: BULLS
echo ===================================================
echo.
if not exist "%~dp0whatsapp-service\auth_info\creds.json" (
    echo First-time setup detected: scan the QR code below in WhatsApp ^> Linked Devices.
    echo.
    node "%~dp0whatsapp-service\src\index.js" --setup
) else (
    node "%~dp0whatsapp-service\src\index.js"
)
pause
