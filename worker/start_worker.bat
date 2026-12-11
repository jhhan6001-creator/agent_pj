@echo off
chcp 65001 >nul
REM eztem-worker 실행 (같은 폴더 .env 에 EZTEM_SERVER / EZTEM_TOKEN 을 넣어 두면 더블클릭으로 켜집니다)
cd /d "%~dp0"
python -m pip install -q -r requirements.txt
python eztem_worker.py %*
pause
