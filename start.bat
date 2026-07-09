@echo off
rem One-click launcher for Windows: creates the virtual environment and
rem installs dependencies on first run, then starts the web UI.
cd /d "%~dp0"

if not exist venv (
    echo First run: creating virtual environment...
    py -3 -m venv venv 2>nul || python -m venv venv
    if errorlevel 1 (
        echo Could not create a virtual environment. Install Python 3.10+ from python.org first.
        pause
        exit /b 1
    )
    echo Installing dependencies...
    venv\Scripts\python -m pip install --upgrade pip
    venv\Scripts\python -m pip install -r requirements.txt
    if errorlevel 1 (
        echo Dependency installation failed. See the output above.
        pause
        exit /b 1
    )
)

venv\Scripts\python -m streamlit run app.py
pause
