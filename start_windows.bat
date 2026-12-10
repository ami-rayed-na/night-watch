@echo off
cd /d "%~dp0"
py -m pip install -r requirements.txt
if errorlevel 1 (
 pause
 exit /b 1
)
if exist .env (py -m uvicorn main:app --env-file .env --host 0.0.0.0 --port 8000 --workers 1) else (py -m uvicorn main:app --host 0.0.0.0 --port 8000 --workers 1)
pause
