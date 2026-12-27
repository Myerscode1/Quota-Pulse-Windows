@echo off
setlocal
set "python=%USERPROFILE%\AppData\Local\Programs\Python\Python314\pythonw.exe"
if exist "%~dp0runtime\pythonw.exe" set "python=%~dp0runtime\pythonw.exe"
if not exist "%python%" (
    echo Python 3.14 with Tk is required.
    pause
    exit /b 1
)
start "" "%python%" "%~dp0type_b\pet.pyw"
