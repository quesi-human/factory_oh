@echo off
setlocal
pushd "%~dp0"
set "PYTHONUTF8=1"
set "runtime=%~dp0..\.venv\Scripts\python.exe"
if not exist "%runtime%" set "runtime=%USERPROFILE%\.cache\codex-runtimes\codex-primary-runtime\dependencies\python\python.exe"
if not exist "%runtime%" set "runtime=python"
if exist "..\.runtime\cv2" set "PYTHONPATH=%~dp0..\.runtime"
echo Factory OH dashboard - Press Ctrl+C to stop the simulation server.
"%runtime%" -B dashboard.py
if errorlevel 1 pause
popd
endlocal
