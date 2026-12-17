@echo off
setlocal
pushd "%~dp0"
set "PYTHONUTF8=1"
set "runtime=%~dp0..\.venv\Scripts\python.exe"
if not exist "%runtime%" set "runtime=%USERPROFILE%\.cache\codex-runtimes\codex-primary-runtime\dependencies\python\python.exe"
if not exist "%runtime%" set "runtime=python"
if exist "..\.runtime\cv2" set "PYTHONPATH=%~dp0..\.runtime"
"%runtime%" -B -c "import cv2, tkinter"
if errorlevel 1 (
    echo Install Tkinter and requirements-vision.txt in the selected Python.
    pause
    exit /b 1
)
if /i "%~1"=="team" (
    "%runtime%" -B team_drive.py
) else (
    "%runtime%" -B live_drive.py
)
if errorlevel 1 pause
popd
endlocal
