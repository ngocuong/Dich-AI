@echo off
chcp 65001 >nul
cd /D "%~dp0"
set "PY="
if exist "VideoLingo\.venv\Scripts\python.exe" set "PY=VideoLingo\.venv\Scripts\python.exe"
if not defined PY call :find
if not defined PY goto :install
%PY% videolingo.py %*
if errorlevel 1 pause
exit /b

:find
rem "python" tren Windows co the chi la lien ket Microsoft Store (khong chay duoc), nen phai thu chay that.
py -3 --version >nul 2>nul
if not errorlevel 1 (set "PY=py -3" & goto :eof)
python --version >nul 2>nul
if not errorlevel 1 (set "PY=python" & goto :eof)
goto :eof

:install
echo.
echo May nay chua co Python (hoac chi co lien ket Microsoft Store, khong chay duoc).
echo VideoLingo can Python 3.10 tro len.
where winget >nul 2>nul
if errorlevel 1 goto :manual
choice /C YN /M "Tu cai Python 3.12 bang winget bay gio"
if errorlevel 2 goto :manual
winget install -e --id Python.Python.3.12 --scope user --accept-package-agreements --accept-source-agreements
if errorlevel 1 goto :manual
echo.
echo Da cai xong Python. Hay DONG cua so nay roi bam doi "Mo VideoLingo.bat" lan nua.
pause
exit /b

:manual
echo.
echo Hay cai Python 3.12 tai https://www.python.org/downloads/windows/
echo Khi cai, TICK o "Add python.exe to PATH". Cai xong, bam doi "Mo VideoLingo.bat" lan nua.
pause
exit /b 1
