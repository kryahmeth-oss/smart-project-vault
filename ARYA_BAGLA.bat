@echo off
setlocal
cd /d "%~dp0"
call "%~dp0DIL.bat"
call "%~dp0PYBUL.bat"
if errorlevel 1 (
  pause
  exit /b 1
)
set "SORU1=ARYA folder (the one containing arya.py): "
set "SORU2=Press Enter to install, or type remove to uninstall: "
if "%SPVLANG%"=="tr" set "SORU1=ARYA klasoru (icinde arya.py olan): "
if "%SPVLANG%"=="tr" set "SORU2=Kurmak icin Enter, kaldirmak icin kaldir yazin: "
set /p "HEDEF=%SORU1%"
set /p "ISLEM=%SORU2%"
set "EK="
if /i "%ISLEM%"=="kaldir" set "EK=--kaldir"
if /i "%ISLEM%"=="remove" set "EK=--kaldir"
"%PYEXE%" "%~dp0entegrasyon\kancalar.py" arya "%HEDEF:"=%" %EK%
pause
