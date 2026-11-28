@echo off
cd /d "%~dp0"

if "%~1"=="" (
    set /p "F=Drag a video into this window and press Enter: "
) else (
    set "F=%~1"
)
set "F=%F:"=%"

where ffplay >nul 2>nul && (set "AUDIO=--audio") || (set "AUDIO=")

py termvideo.py "%F%" --loop %AUDIO% %2 %3 %4
rem the window closes by itself; it stays open only if something went wrong
if errorlevel 1 pause
exit
