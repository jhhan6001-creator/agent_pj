@echo off
rem Stop the RD-AX Core 24H supervisor and all of its child processes.
setlocal
cd /d "%~dp0.."
set PYTHONUTF8=1
set "PY=python"
if exist ".venv\Scripts\python.exe" set "PY=.venv\Scripts\python.exe"
"%PY%" scripts\supervisor.py --stop
timeout /t 12 /nobreak >nul
"%PY%" scripts\supervisor.py --status
pause
