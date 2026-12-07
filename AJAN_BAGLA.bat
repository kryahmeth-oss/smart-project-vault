@echo off
setlocal
cd /d "%~dp0"
call "%~dp0DIL.bat"
call "%~dp0PYBUL.bat"
if errorlevel 1 (
  pause
  exit /b 1
)
set "SORU1=Agent Center folder: "
set "SORU2=Press Enter to install, or type remove to uninstall: "
if "%SPVLANG%"=="tr" set "SORU1=Ajan Merkezi klasoru: "
if "%SPVLANG%"=="tr" set "SORU2=Kurmak icin Enter, kaldirmak icin kaldir yazin: "
set /p "HEDEF=%SORU1%"
set /p "ISLEM=%SORU2%"
set "EK="
if /i "%ISLEM%"=="kaldir" set "EK=--kaldir"
if /i "%ISLEM%"=="remove" set "EK=--kaldir"
set "MDB="
set "SORU3=Full path of the Agent Center database (merkez.sqlite3): "
if "%SPVLANG%"=="tr" set "SORU3=Ajan Merkezi veritabani (merkez.sqlite3) tam yolu: "
if not defined EK set /p "MDB=%SORU3%"
"%PYEXE%" "%~dp0entegrasyon\kancalar.py" ajan "%HEDEF:"=%" %EK% --merkez-db "%MDB%"
pause
