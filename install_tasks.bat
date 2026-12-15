@echo off
rem Register Deli e+ auto check-in scheduled tasks.
rem Mon-Fri only, each run waits a random 60-180 seconds before check-in.
rem Re-run this file anytime to (re)create the tasks. Run as the logged-in user.
setlocal
set "BAT=%~dp0run_checkin.bat"
set "ARGS=--delay 60 180 checkin"
set "DAYS=MON,TUE,WED,THU,FRI"

if not exist "%BAT%" (
  echo [ERROR] run_checkin.bat not found in %~dp0
  exit /b 1
)

call :Create DeliCheckIn_Morning   08:50
call :Create DeliCheckIn_Noon      12:05
call :Create DeliCheckIn_Afternoon 14:50
call :Create DeliCheckIn_Evening   18:05

echo.
echo === Current tasks ===
schtasks /query /fo table | findstr /i "DeliCheckIn"
echo.
echo Done. To remove: schtasks /delete /tn "DeliCheckIn_Morning" /f
exit /b 0

:Create
schtasks /create /tn "%~1" /tr "%BAT% %ARGS%" /sc weekly /d %DAYS% /st %~2 /f >nul 2>&1
if errorlevel 1 (
  echo [FAILED] %~1 %~2
) else (
  echo [OK]     %~1  %~2  Mon-Fri
)
exit /b 0
