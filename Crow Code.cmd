@echo off
setlocal
set "PYW=%LOCALAPPDATA%\Programs\Crow Translate\overlay-env\Scripts\pythonw.exe"
if exist "%PYW%" (
    start "" "%PYW%" -B "%~dp0crow_code.pyw"
) else (
    start "" pyw.exe -3.12 -B "%~dp0crow_code.pyw"
)
