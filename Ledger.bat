@echo off
rem RH Ledger for Windows: double-click to open it. The first time, it sets everything up.
rem Every time, it checks for updates first. Keep this file inside the ledger folder.
cd /d "%~dp0"
if exist ".venv\Scripts\python.exe" (
  ".venv\Scripts\python.exe" launch.py
  goto done
)
py -3 -c "import sys; sys.exit(sys.version_info < (3, 11))" >nul 2>&1
if not errorlevel 1 (
  py -3 launch.py
  goto done
)
python -c "import sys; sys.exit(sys.version_info < (3, 11))" >nul 2>&1
if not errorlevel 1 (
  python launch.py
  goto done
)
echo RH Ledger needs Python 3.11 or newer.
echo Install it from https://www.python.org/downloads/ and tick "Add python.exe to PATH",
echo then double-click Ledger.bat again.
pause
exit /b 1
:done
if errorlevel 1 (
  pause
  exit /b 1
)
timeout /t 5 >nul
