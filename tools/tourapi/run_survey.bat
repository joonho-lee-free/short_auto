@echo off
set PYTHONUTF8=1
set PYTHONIOENCODING=utf-8
cd /d "%~dp0"
echo [%date% %time%] start >> run_log.txt
where uv >nul 2>nul
if errorlevel 1 goto trypy
echo using uv >> run_log.txt
uv run --no-project --python 3.11 python survey_busan_photos.py
echo exit code %errorlevel% >> run_log.txt
goto end
:trypy
where py >nul 2>nul
if errorlevel 1 goto trypython
echo using py >> run_log.txt
py -3 survey_busan_photos.py
echo exit code %errorlevel% >> run_log.txt
goto end
:trypython
where python >nul 2>nul
if errorlevel 1 goto nopython
echo using python >> run_log.txt
python survey_busan_photos.py
echo exit code %errorlevel% >> run_log.txt
goto end
:nopython
echo no python found >> run_log.txt
echo Python not found.
:end
echo.
echo Press any key to close.
pause >nul
