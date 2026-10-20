@echo off
rem One-time setup: analyzer environment, Rubber Band (for transitions) and the Resolve menu items.
rem Needs Python 3 and ffmpeg on PATH.
cd /d "%~dp0"
if not exist .venv\Scripts\python.exe python -m venv .venv
.venv\Scripts\python -m pip install --upgrade pip
.venv\Scripts\python -m pip install torch --index-url https://download.pytorch.org/whl/cpu
.venv\Scripts\python -m pip install -r requirements.txt
if not exist tools\rubberband\rubberband-r3.exe (
  mkdir tools 2>nul
  curl -L -o tools\rubberband.zip https://breakfastquay.com/files/releases/rubberband-4.0.0-gpl-executable-windows.zip
  tar -xf tools\rubberband.zip -C tools
  ren tools\rubberband-4.0.0-gpl-executable-windows rubberband
  del tools\rubberband.zip
)
python install_menu.py
pause
