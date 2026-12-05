@echo off
setlocal
title Macro-ETF setup
rem uv and Claude Code are usually installed here. Add it in case PATH is not updated yet.
set "PATH=%USERPROFILE%\.local\bin;%PATH%"
rem Use uv.lock as it is. Do not try to update it.
set "UV_FROZEN=1"
set "PYTHONUTF8=1"
chcp 65001 >nul
cd /d "%~dp0macro-etf-app"
if errorlevel 1 goto failed
where uv >nul 2>nul
if errorlevel 1 goto no_uv
if not exist ".env" copy /y ".env.example" ".env" >nul
uv sync
if errorlevel 1 goto failed
echo.
echo Setup finished. Next, run 2_check.bat.
pause
exit /b 0

:no_uv
echo uv is not installed. Opening README.txt (step 2).
start "" notepad.exe "%~dp0README.txt"
pause
exit /b 1

:failed
echo.
echo Setup failed. Check the internet connection and try again.
pause
exit /b 1
