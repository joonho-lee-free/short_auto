@echo off
title ShortsAuto Server
rem wait for network and drivers after boot
timeout /t 30 /nobreak >nul
cd /d "%~dp0..\.."
if not exist logs mkdir logs
echo [%date% %time%] server start >> logs\server_start.log
start "CommentBot" /min cmd /c ""%APPDATA%\uv\python\cpython-3.11-windows-x86_64-none\python.exe" -u tools\comments\comment_bot.py >> logs\comment_bot.log 2>&1"
call pnpm dev
echo [%date% %time%] server stopped (code %errorlevel%) >> logs\server_start.log
pause
