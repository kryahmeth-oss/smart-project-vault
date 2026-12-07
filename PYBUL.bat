@echo off
rem SPV'yi calistirabilen Python'u bulup PYEXE degiskenine yazar. Adaylar gercekten calistirilarak denenir,
rem boylece Microsoft Store'un sahte python.exe kisayolu elenir. Bulunamazsa cikis kodu 1.
set "PYEXE="
call :dene "%~dp0.venv\Scripts\python.exe"
for /f "delims=" %%P in ('where python.exe 2^>nul') do call :dene "%%P"
for /f "delims=" %%P in ('py -3 -c "import sys; print(sys.executable)" 2^>nul') do call :dene "%%P"
if defined PYEXE exit /b 0
if "%SPVLANG%"=="tr" (echo SPV bagimliliklari olan bir Python bulunamadi. Once KURULUM.bat dosyasini calistirin.) else (echo No Python with the SPV dependencies was found. Run KURULUM.bat ^(setup^) first.)
exit /b 1

:dene
if defined PYEXE exit /b 0
if not exist "%~1" exit /b 0
"%~1" -c "import tkinter, boto3, win32crypt, truststore" >nul 2>&1
if not errorlevel 1 set "PYEXE=%~1"
exit /b 0
