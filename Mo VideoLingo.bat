@echo off
chcp 65001 >nul
cd /D "%~dp0"
where py >nul 2>nul && (set "PY=py -3") || (set "PY=python")
if exist "VideoLingo\.venv\Scripts\python.exe" set "PY=VideoLingo\.venv\Scripts\python.exe"
%PY% videolingo.py %*
if errorlevel 1 pause
