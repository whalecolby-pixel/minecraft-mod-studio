@echo off
rem Start Minecraft Mod Studio on Windows (double-click this file).
rem The first run sets up a private Python environment; later runs update packages when needed.
cd /d "%~dp0"
where py >/dev/null 2>/dev/null && (set "PY=py -3") || (set "PY=python")
if not exist .venv (
  echo First run: setting up, this takes a minute...
  %PY% -m venv .venv || goto nopython
  .venv\Scripts\python -m pip install --upgrade pip >nul
)
fc /b requirements.txt .venv\requirements-installed >/dev/null 2>nul
if errorlevel 1 (
  echo Installing or updating Python packages...
  .venv\Scripts\python -m pip install -r requirements.txt || goto failed
  copy /y requirements.txt .venv\requirements-installed >nul
)
start "" .venv\Scripts\pythonw -m modstudio %*
exit /b 0
:nopython
echo Python 3.12 or newer is needed. Get it from https://www.python.org/downloads/ and tick "Add python.exe to PATH".
pause
exit /b 1
:failed
echo Installing packages failed. Check your internet connection and try again.
pause
exit /b 1
