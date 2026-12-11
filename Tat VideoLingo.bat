@echo off
chcp 65001 >nul
cd /D "%~dp0"
set "PY="
if exist "VideoLingo\.venv\Scripts\python.exe" set "PY=VideoLingo\.venv\Scripts\python.exe"
if not defined PY (py -3 --version >nul 2>nul && set "PY=py -3")
if not defined PY (python --version >nul 2>nul && set "PY=python")
if not defined PY (
  echo Khong tim thay Python nen khong co gi dang chay de tat.
  pause
  exit /b 1
)
%PY% videolingo.py --stop
