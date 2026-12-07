@echo off
setlocal
cd /d "%~dp0"
call "%~dp0DIL.bat"
call "%~dp0PYBUL.bat"
if errorlevel 1 goto fail
echo Python: %PYEXE%
"%PYEXE%" -c "from mcp.server.fastmcp import FastMCP" >nul 2>&1
if not errorlevel 1 goto kayit
if "%SPVLANG%"=="tr" (echo mcp paketi kuruluyor...) else (echo Installing the mcp package...)
"%PYEXE%" -m pip install mcp
if errorlevel 1 goto fail
:kayit
set "SONUC=0"
set "BULUNAN=0"
where claude >nul 2>&1
if errorlevel 1 goto codexkayit
set "BULUNAN=1"
call claude mcp remove --scope user smart_project_vault_community >nul 2>&1
call claude mcp add --scope user smart_project_vault_community -- "%PYEXE%" "%~dp0spv_mcp.py"
if errorlevel 1 set "SONUC=1"
:codexkayit
where codex >nul 2>&1
if errorlevel 1 goto bitti
set "BULUNAN=1"
call codex mcp add smart_project_vault_community -- "%PYEXE%" "%~dp0spv_mcp.py"
if errorlevel 1 set "SONUC=1"
:bitti
if "%BULUNAN%"=="0" (
  if "%SPVLANG%"=="tr" (echo Claude veya Codex komutu bulunamadi; kayit yapilmadi.) else (echo Neither the Claude nor the Codex command was found; nothing was registered.)
  pause
  exit /b 1
)
if "%SONUC%"=="1" (
  if "%SPVLANG%"=="tr" (echo Kayitlardan biri BASARISIZ. Yukaridaki hatayi inceleyin.) else (echo One of the registrations FAILED. Check the error above.)
  pause
  exit /b 1
)
if "%SPVLANG%"=="tr" (set "SONSOZ=Bitti. Geri almak icin:") else (set "SONSOZ=Done. To undo:")
echo %SONSOZ%  claude mcp remove --scope user smart_project_vault_community   /   codex mcp remove smart_project_vault_community
pause
exit /b 0
:fail
if "%SPVLANG%"=="tr" (echo SPV MCP baglantisi kurulamadi. Yukaridaki hatayi inceleyin.) else (echo The SPV MCP connection could not be set up. Check the error above.)
pause
exit /b 1
