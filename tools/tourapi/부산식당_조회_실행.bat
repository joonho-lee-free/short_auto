@echo off
chcp 65001 > nul
cd /d "%~dp0"
where py > nul 2>&1
if %errorlevel%==0 (
  py -3 "busan_food.py"
) else (
  python "busan_food.py"
)
echo.
pause
