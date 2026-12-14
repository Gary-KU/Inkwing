@echo off
py -3.12 -B "%~dp0install.py"
if errorlevel 1 pause
