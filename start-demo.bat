@echo off
powershell.exe -NoProfile -ExecutionPolicy Bypass -File "%~dp0run.ps1" -Demo -DataDir "%~dp0data\demo" %*
if errorlevel 1 pause
