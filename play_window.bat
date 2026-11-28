@echo off
cd /d "%~dp0"

if "%~1"=="" (
    set /p "F=Drag a video into this window and press Enter: "
) else (
    set "F=%~1"
)
set "F=%F:"=%"

where ffplay >nul 2>nul && (set "AUDIO=--audio") || (set "AUDIO=")

where pyw >nul 2>nul || goto nopyw
rem pyw has no console: this cmd window closes right away, errors show in a message box
start "" pyw termvideo.py "%F%" --window --loop %AUDIO% %2 %3 %4
exit

:nopyw
py termvideo.py "%F%" --window --loop %AUDIO% %2 %3 %4
if errorlevel 1 pause
exit
