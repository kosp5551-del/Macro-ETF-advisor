@echo off
rem Macro-ETF workstation launcher (used by the desktop shortcut).
rem If the app is already running, just open the browser. Otherwise start it here.
rem Closing this window stops the app.
title Macro-ETF Workstation
cd /d "%~dp0.."
curl.exe -s -o nul -m 2 http://127.0.0.1:8010/health
if %errorlevel%==0 (
  start "" http://127.0.0.1:8010
  exit /b 0
)
echo Starting the app. Close this window to stop it.
uv run app
if errorlevel 1 pause