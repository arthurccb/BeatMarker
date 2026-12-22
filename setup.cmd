@echo off
setlocal
rem One-time setup for BeatMarker (Windows, DaVinci Resolve Studio 21.0.4+).
rem Creates .venv, installs beat_this + PyTorch (CPU), downloads the ~78 MB model,
rem downloads Rubber Band R3 (GPLv2+) into tools\rubberband, and registers Resolve menu items.

cd /d "%~dp0"

set "PY_CMD="
py -3 -c "import sys; assert sys.version_info >= (3, 10)" >nul 2>nul && set "PY_CMD=py -3"
if not defined PY_CMD (
  python -c "import sys; assert sys.version_info >= (3, 10)" >nul 2>nul && set "PY_CMD=python"
)
if not defined PY_CMD (
  echo [ERROR] Python 3.10 or newer was not found on PATH.
  echo Install Python 3 from https://www.python.org/downloads/ ^(check "Add python.exe to PATH"^), then re-run setup.cmd.
  goto :fail
)

set "MISSING_FFMPEG="
where ffmpeg >nul 2>nul
if errorlevel 1 (
  set "MISSING_FFMPEG=1"
  echo [WARNING] ffmpeg was not found on PATH. BeatMarker needs ffmpeg to read audio.
  echo           Install it with: winget install Gyan.FFmpeg
  echo           ^(or set BEATMARKER_FFMPEG to your ffmpeg.exe path^).
  echo.
)

if not exist ".venv\Scripts\python.exe" (
  echo Creating virtual environment in .venv ...
  %PY_CMD% -m venv .venv
  if errorlevel 1 goto :fail
)

echo Upgrading pip ...
".venv\Scripts\python.exe" -m pip install --upgrade pip
if errorlevel 1 goto :fail

echo Installing PyTorch and TorchAudio ^(CPU^)...
".venv\Scripts\python.exe" -m pip install torch torchaudio --index-url https://download.pytorch.org/whl/cpu
if errorlevel 1 goto :fail

echo Installing BeatMarker dependencies ...
".venv\Scripts\python.exe" -m pip install -r requirements.txt
if errorlevel 1 goto :fail

echo Downloading beat_this model checkpoint ^(~78 MB, cached in %%USERPROFILE%%\.cache\torch^)...
".venv\Scripts\python.exe" -c "from beat_this.inference import Audio2Beats; Audio2Beats(checkpoint_path='final0', device='cpu', dbn=False)"
if errorlevel 1 goto :fail

if not exist "tools\rubberband\rubberband-r3.exe" (
  echo Downloading Rubber Band R3 CLI ^(GPLv2+^) into tools\rubberband ...
  if not exist "tools" mkdir "tools"
  if exist "tools\rubberband-4.0.0-gpl-executable-windows" rmdir /s /q "tools\rubberband-4.0.0-gpl-executable-windows"
  curl -fL -o "tools\rubberband.zip" "https://breakfastquay.com/files/releases/rubberband-4.0.0-gpl-executable-windows.zip"
  if errorlevel 1 goto :fail
  tar -xf "tools\rubberband.zip" -C "tools"
  if errorlevel 1 goto :fail
  if exist "tools\rubberband" rmdir /s /q "tools\rubberband"
  ren "tools\rubberband-4.0.0-gpl-executable-windows" "rubberband"
  if errorlevel 1 goto :fail
  del /q "tools\rubberband.zip"
  if not exist "tools\rubberband\rubberband-r3.exe" (
    echo [ERROR] Expected tools\rubberband\rubberband-r3.exe after extraction.
    goto :fail
  )
)

echo Registering DaVinci Resolve Utility menu items ...
".venv\Scripts\python.exe" install_menu.py
if errorlevel 1 goto :fail

echo.
echo BeatMarker setup complete!
if defined MISSING_FFMPEG (
  echo Reminder: install ffmpeg before running BeatMarker inside Resolve ^(winget install Gyan.FFmpeg^).
)
echo Restart DaVinci Resolve Studio, then open Workspace ^> Scripts ^> Utility ^> BeatMarker.
pause
exit /b 0

:fail
echo.
echo [ERROR] BeatMarker setup failed. Review the message above and re-run setup.cmd.
pause
exit /b 1
