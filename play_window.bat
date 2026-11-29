@echo off
cd /d "%~dp0"

set "F=%~1"
if not defined F set /p "F=Drag a video into this window and press Enter: "
if not defined F exit /b 1
set "F=%F:"=%"
rem names with commas / semicolons / = are split into several arguments by cmd: glue them back
if not exist "%F%" set "F=%*"
set "F=%F:"=%"

if exist "%F%" goto found
echo File not found: "%F%"
pause
exit /b 1

:found
where ffplay >nul 2>nul && (set "AUDIO=--audio") || (set "AUDIO=")

where pyw >nul 2>nul || goto nopyw
rem pyw has no console: this cmd window closes right away, errors show in a message box
start "" pyw termvideo.py "%F%" --window --loop %AUDIO%
exit

:nopyw
py termvideo.py "%F%" --window --loop %AUDIO%
if errorlevel 1 pause
exit
