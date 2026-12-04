@echo off
cd /d "%~dp0"
if not exist ".venv\Scripts\python.exe" (
    echo [1/2] Creating virtual environment and installing dependencies...
    python -m venv .venv
    ".venv\Scripts\python.exe" -m pip install -r requirements.txt
)
if not exist "data\logistics_ops.db" (
    echo Initializing Demo Database and Power BI Star Schema...
    ".venv\Scripts\python.exe" scripts\init_demo.py
)
echo Launching Logistics AI Control Tower (Streamlit)...
".venv\Scripts\streamlit.exe" run app\streamlit_app.py
pause
