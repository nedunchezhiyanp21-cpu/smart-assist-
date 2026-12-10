@echo off
title XGroupOfTech Smart Assist - Online Cloudflare Host
echo ========================================================
echo      STARTING XGROUPOFTECH SMART ASSIST - ONLINE HOSTING
echo ========================================================
echo.

:: 1. Start Python App Server in background
echo [1/2] Launching Python Flask Web Server on Port 5000...
start /B "" python app.py

:: Wait 3 seconds for server initialization
timeout /t 3 /nobreak >nul

:: 2. Start Cloudflare Tunnel for secure public HTTPS
echo [2/2] Launching Cloudflare HTTPS Public Tunnel...
echo.
echo ========================================================
echo LIVE PUBLIC LINK:
echo https://ent-delaware-vampire-connect.trycloudflare.com
echo ========================================================
echo.

if exist "%TEMP%\cloudflared.exe" (
    "%TEMP%\cloudflared.exe" tunnel --url http://127.0.0.1:5000
) else (
    echo Cloudflared binary not found in temp, running local app only.
    python app.py
)
pause
