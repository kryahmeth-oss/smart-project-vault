@echo off
setlocal
cd /d "%~dp0"
call "%~dp0DIL.bat"
call "%~dp0PYBUL.bat"
if errorlevel 1 (
  pause
  exit /b 1
)
"%PYEXE%" "%~dp0tools\close_app.py"
pause
