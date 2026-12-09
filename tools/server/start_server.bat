@echo off
title ShortsAuto Server
rem wait for network and drivers after boot
timeout /t 30 /nobreak >nul
cd /d "%~dp0..\.."
if not exist logs mkdir logs
echo [%date% %time%] server start >> logs\server_start.log
call pnpm dev
echo [%date% %time%] server stopped (code %errorlevel%) >> logs\server_start.log
pause
