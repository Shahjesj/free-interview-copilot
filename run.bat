@echo off
REM Run Free Interview Copilot on Windows (no Python install needed if you
REM use the .exe from a Release; with Python installed, this runs run.py).
REM Put your API key in a .env file next to this script (see .env.example).
cd /d %~dp0
if exist dist\FreeInterviewCopilot.exe (
    start "" dist\FreeInterviewCopilot.exe
    exit /b 0
)
if exist .venv\Scripts\python.exe (
    .venv\Scripts\python.exe run.py
    exit /b 0
)
python run.py
