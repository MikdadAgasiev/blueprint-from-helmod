@echo off
setlocal
cd /d "%~dp0"
tasklist /FI "IMAGENAME eq factorio.exe" | find /i "factorio.exe" >nul
if not errorlevel 1 (
 echo Close Factorio before launching BFH Worker.
 pause
 exit /b 1
)
if not exist "%ProgramFiles(x86)%\Steam\steam.exe" (
 echo Steam not found.
 pause
 exit /b 1
)
start "" "%~dp0BFH-Worker\BFH-Worker.exe" --sync
