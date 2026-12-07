@echo off
setlocal
cd /d "%~dp0"
call "%~dp0DIL.bat"
set "PYEXE=%~dp0.venv\Scripts\python.exe"
if not exist "%PYEXE%" (
  for /f "delims=" %%P in ('where python.exe 2^>nul') do (
    set "PYEXE=%%P"
    goto shortcut
  )
)
if not exist "%PYEXE%" (
  if "%SPVLANG%"=="tr" (echo KURULUM.bat dosyasini calistirin.) else (echo Run KURULUM.bat ^(setup^) first.)
  pause
  exit /b 1
)
:shortcut
"%PYEXE%" "%~dp0tools\shortcut.py"
pause
