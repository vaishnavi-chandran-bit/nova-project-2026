@echo off
REM One-command start for Windows: double-click this file, or run  run.bat  in a terminal.
REM Extra arguments are passed to run.py, for example:  run.bat --port 9000
cd /d "%~dp0"

set PY=python
where python >nul 2>nul
if errorlevel 1 (
  where py >nul 2>nul
  if errorlevel 1 (
    echo Python 3.10 or newer is required. Install it from https://www.python.org/downloads/
    echo and tick the box that says Add Python to PATH during setup.
    pause
    exit /b 1
  )
  set PY=py -3
)

if not exist .venv\Scripts\python.exe (
  echo Creating virtual environment, first run only...
  %PY% -m venv .venv
  if errorlevel 1 (
    echo Could not create the virtual environment.
    pause
    exit /b 1
  )
)

.venv\Scripts\python.exe -m pip install -q -r requirements.txt
if errorlevel 1 (
  echo Installing the requirements failed. Check your internet connection and try again.
  pause
  exit /b 1
)

.venv\Scripts\python.exe run.py %*
pause
