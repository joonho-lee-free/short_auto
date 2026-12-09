@echo off
chcp 65001 > nul
cd /d "%~dp0"
where py > nul 2>&1
if %errorlevel%==0 (
  py -3 "부산식당_조회.py"
) else (
  python "부산식당_조회.py"
)
echo.
pause
