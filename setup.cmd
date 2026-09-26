@echo off
rem One-time setup: analyzer environment + Resolve menu item. Needs Python 3 and ffmpeg on PATH.
cd /d "%~dp0"
if not exist .venv\Scripts\python.exe python -m venv .venv
.venv\Scripts\python -m pip install --upgrade pip
.venv\Scripts\python -m pip install torch --index-url https://download.pytorch.org/whl/cpu
.venv\Scripts\python -m pip install -r requirements.txt
python install_menu.py
pause
