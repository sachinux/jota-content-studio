@echo off
rem Double-click to open JOTA Content Studio. Runs only on this PC (127.0.0.1). Close this window to stop it.
rem First run creates the .venv and installs the pinned packages (needs Python 3.11 or newer and internet).
cd /d "%~dp0"
set PORT=8501
set URL=http://127.0.0.1:%PORT%
set PYTHONUTF8=1

if not exist ".venv\Scripts\streamlit.exe" (
  echo First run: setting up. This takes about two minutes.
  where py >nul 2>nul
  if errorlevel 1 (
    echo Python is not installed. Install Python 3.11 or newer from python.org and tick "Add to PATH", then run this again.
    pause
    exit /b 1
  )
  py -3 -c "import sys; sys.exit(0 if sys.version_info >= (3,11) else 1)"
  if errorlevel 1 (
    echo Python 3.11 or newer is required. Install it from python.org, then run this again.
    pause
    exit /b 1
  )
  py -3 -m venv .venv
  if errorlevel 1 (
    echo Could not create the .venv folder.
    pause
    exit /b 1
  )
  ".venv\Scripts\python.exe" -m pip install --upgrade pip
  ".venv\Scripts\python.exe" -m pip install -r requirements.txt
  if errorlevel 1 (
    echo Install failed. Check the internet connection and run this again.
    pause
    exit /b 1
  )
)

if not exist ".env" (
  if exist ".env.example" copy /y ".env.example" ".env" >nul
)

start "" "%URL%"
".venv\Scripts\streamlit.exe" run app.py --server.port %PORT% --server.headless true --server.address 127.0.0.1
pause
