@echo off
echo Starting NetScope AI...
cd /d "%~dp0"

if exist .venv313\Scripts\python.exe (
    echo Using Python 3.13 virtual environment...
    .venv313\Scripts\python.exe app.py
) else if exist .venv\Scripts\python.exe (
    echo Using legacy virtual environment...
    .venv\Scripts\python.exe app.py
) else (
    echo No virtual environment found. Trying system Python...
    python app.py
)
pause
