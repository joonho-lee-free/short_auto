@echo off
cd /d "%~dp0"
set PYTHONUTF8=1
set PYTHONIOENCODING=utf-8
set TOOL=%~dp0..\..\..\tools\tourapi\download_selected.py
where uv >nul 2>nul
if errorlevel 1 goto trypy
uv run --no-project --python 3.11 python "%TOOL%" "%~dp0."
goto end
:trypy
py -3 "%TOOL%" "%~dp0."
:end
echo.
echo Press any key to close.
pause >nul
