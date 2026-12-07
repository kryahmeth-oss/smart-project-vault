@echo off
rem Interface language: language.txt in the data folder (en/tr). English if the file does not exist.
set "SPVLANG=en"
set "SPVDATA=%LOCALAPPDATA%\SmartProjectVaultCommunity"
if defined SPV_COMMUNITY_STATE_DIR set "SPVDATA=%SPV_COMMUNITY_STATE_DIR%"
if exist "%SPVDATA%\language.txt" set /p SPVLANG=<"%SPVDATA%\language.txt"
exit /b 0
