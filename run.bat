@echo off
setlocal
cd /d %~dp0
title PoE2 Companion

rem ---------- 1. find Python ----------
call :findpy
if defined PY goto :havepy

echo Python not found. Installing Python 3.12 (one time)...
where winget >nul 2>&1
if %errorlevel%==0 (
  winget install -e --id Python.Python.3.12 --scope user --silent --accept-package-agreements --accept-source-agreements
) else (
  echo winget not available, downloading installer from python.org...
  curl.exe -L -o "%TEMP%\python-setup.exe" https://www.python.org/ftp/python/3.12.7/python-3.12.7-amd64.exe
  "%TEMP%\python-setup.exe" /quiet InstallAllUsers=0 PrependPath=1 Include_launcher=1
)
call :findpy
if not defined PY (
  echo.
  echo Could not install Python automatically.
  echo Install it manually from https://www.python.org/downloads/ and check "Add python.exe to PATH".
  pause
  exit /b 1
)

:havepy
echo Using Python: %PY%

rem ---------- 2. libraries ----------
%PY% -m pip install -r requirements.txt --quiet --disable-pip-version-check
if errorlevel 1 (
  echo Failed to install libraries. Check your internet connection.
  pause
  exit /b 1
)

rem ---------- 3. start ----------
%PY% app.py
pause
exit /b 0

:findpy
set PY=
py -3 --version >nul 2>&1 && set "PY=py -3" && exit /b 0
python -c "import sys" >nul 2>&1 && set "PY=python" && exit /b 0
if exist "%LocalAppData%\Programs\Python\Launcher\py.exe" set "PY="%LocalAppData%\Programs\Python\Launcher\py.exe" -3" && exit /b 0
for /d %%D in ("%LocalAppData%\Programs\Python\Python3*") do if exist "%%D\python.exe" set "PY="%%D\python.exe""
exit /b 0
