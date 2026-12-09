@echo off
echo Power settings for always-on server (plugged in)
powercfg /change standby-timeout-ac 0
powercfg /change hibernate-timeout-ac 0
powercfg /change disk-timeout-ac 0
powercfg /change monitor-timeout-ac 30
echo Done: never sleep, monitor off after 30 min.
pause
