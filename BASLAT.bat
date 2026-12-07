@echo off
setlocal
cd /d "%~dp0"
call "%~dp0DIL.bat"
set "PYEXE=%~dp0.venv\Scripts\pythonw.exe"
if not exist "%PYEXE%" (
  for /f "delims=" %%P in ('where pythonw.exe 2^>nul') do if not exist "%~dp0.venv\Scripts\pythonw.exe" (
    set "PYEXE=%%P"
    goto launch
  )
)
if not exist "%PYEXE%" (
  if "%SPVLANG%"=="tr" (echo KURULUM.bat dosyasini calistirin.) else (echo Run KURULUM.bat ^(setup^) first.)
  pause
  exit /b 1
)
:launch
start "" "%PYEXE%" "%~dp0spv_app.py"
