@echo off
set STARTUP=%APPDATA%\Microsoft\Windows\Start Menu\Programs\Startup
set LAUNCH=%STARTUP%\shortsauto_server.cmd
> "%LAUNCH%" echo @echo off
>> "%LAUNCH%" echo start "ShortsAuto Server" /min cmd /c "%~dp0start_server.bat"
echo Registered: %LAUNCH%
echo ShortsAuto will start automatically after Windows login.
echo To remove: delete that file.
pause
