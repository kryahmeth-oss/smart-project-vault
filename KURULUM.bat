@echo off
setlocal
chcp 65001 >nul
cd /d "%~dp0"
call "%~dp0DIL.bat"
if "%SPVLANG%"=="tr" (echo SMART PROJECT VAULT COMMUNITY EDITION kurulumu) else (echo SMART PROJECT VAULT COMMUNITY EDITION setup)
if exist ".venv\Scripts\python.exe" goto deps
where py >nul 2>&1
if errorlevel 1 (
  python -m venv .venv
) else (
  py -3.12 -m venv .venv
  if errorlevel 1 py -3 -m venv .venv
)
if errorlevel 1 goto nopython
:deps
".venv\Scripts\python.exe" -c "import sys; assert sys.version_info >= (3,10)"
if errorlevel 1 goto nopython
".venv\Scripts\python.exe" -m pip install -r requirements.txt
if errorlevel 1 goto fail
".venv\Scripts\python.exe" -c "import tkinter,boto3,win32crypt,win32com.client,truststore,spv.service; print('Dependencies OK')"
if errorlevel 1 goto fail
".venv\Scripts\python.exe" tools\restic_indir.py
if errorlevel 1 if "%SPVLANG%"=="tr" (echo UYARI: Restic indirilemedi. Yedekleme icin docs klasorundeki rehbere bakin.) else (echo WARNING: Restic could not be downloaded. See the guide in the docs folder.)
if "%SPVLANG%"=="tr" (echo Kurulum sihirbazi aciliyor...) else (echo Opening the setup wizard...)
".venv\Scripts\python.exe" spv_wizard.py
if "%SPVLANG%"=="tr" (echo Kurulum tamamlandi. Uygulamayi BASLAT.bat ile acin.) else (echo Setup finished. Start the application with BASLAT.bat.)
pause
exit /b 0
:nopython
if "%SPVLANG%"=="tr" (echo Python 3.12 gerekli:  winget install Python.Python.3.12) else (echo Python 3.12 is required:  winget install Python.Python.3.12)
:fail
if "%SPVLANG%"=="tr" (echo Kurulum BASARISIZ. Yukaridaki hatayi inceleyin.) else (echo Setup FAILED. Check the error above.)
pause
exit /b 1
