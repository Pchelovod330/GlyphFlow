@echo off
cd /d "%~dp0"
py settings.py
if errorlevel 1 pause
