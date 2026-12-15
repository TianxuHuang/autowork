@echo off
rem Deli e+ auto check-in launcher, triggered by Windows Task Scheduler.
rem Usage: run_checkin.bat [checkin^|status]   (default: checkin)
setlocal
cd /d "%~dp0"

set "PY=D:\ProgramData\anaconda3\python.exe"
set "LOG=%~dp0checkin_run.log"
set "ARGS=%*"
if "%ARGS%"=="" set "ARGS=checkin"

echo [%date% %time%] start %ARGS% >> "%LOG%"
"%PY%" deli_checkin.py %ARGS% >> "%LOG%" 2>&1
set "CODE=%errorlevel%"
echo [%date% %time%] exit=%CODE% >> "%LOG%"
exit /b %CODE%
