@echo off
rem Starts the software. Double-click this file.
cd /d "%~dp0"
set PY=
py -3 -c "import sys" >nul 2>&1 && set PY=py -3
if not defined PY python -c "import sys" >nul 2>&1 && set PY=python
if not defined PY (
  echo Python 3.9 or newer is needed. Install it from https://www.python.org/downloads/ and tick "Add to PATH".
  pause
  exit /b 1
)
%PY% -c "import numpy" >nul 2>&1
if errorlevel 1 (
  echo First start: installing NumPy. This needs the internet once.
  %PY% -m pip install --user "numpy>=1.24"
  if errorlevel 1 ( echo NumPy could not be installed. & pause & exit /b 1 )
)
%PY% -m defect_growth %*
pause
