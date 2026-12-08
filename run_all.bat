@echo off
REM Launch Server-1/2/3 on ports 9001/9002/9003, each in its own window (Windows).
cd /d %~dp0
start "Server-1 :9001" cmd /k python app.py --port 9001 --server-name Server-1
start "Server-2 :9002" cmd /k python app.py --port 9002 --server-name Server-2
start "Server-3 :9003" cmd /k python app.py --port 9003 --server-name Server-3
echo Started Server-1 (9001), Server-2 (9002), Server-3 (9003). Close their windows to stop them.
