@echo off
rem ==========================================================================
rem  RD-AX Core 24H launcher (v0.5)
rem  Windows Task Scheduler (RD-AX-Core-24H) runs this file at logon.
rem  It starts scripts\supervisor.py, which keeps the MCP gateway and the core
rem  engine (run.py --mode all) alive and restarts them automatically.
rem  Do NOT close this window. Minimize it. To stop: scripts\stop_rd_ax_24h.bat
rem ==========================================================================
setlocal
title RD-AX Core 24H - do not close (minimize)
cd /d "%~dp0.."
if not exist "logs" mkdir "logs"
set PYTHONUTF8=1
set PYTHONIOENCODING=utf-8
set "PY=python"
if exist ".venv\Scripts\python.exe" set "PY=.venv\Scripts\python.exe"
echo [%date% %time%] start supervisor with %PY% >> "logs\start_rd_ax_24h.log"
"%PY%" scripts\supervisor.py %*
set "CODE=%ERRORLEVEL%"
echo [%date% %time%] supervisor exited with code %CODE% >> "logs\start_rd_ax_24h.log"
exit /b %CODE%
