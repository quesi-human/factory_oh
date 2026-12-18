@echo off
setlocal
pushd "%~dp0"
set "PYTHONUTF8=1"
set "runtime=%~dp0..\.venv\Scripts\python.exe"
if not exist "%runtime%" set "runtime=%USERPROFILE%\.cache\codex-runtimes\codex-primary-runtime\dependencies\python\python.exe"
if not exist "%runtime%" set "runtime=python"
if exist "..\.runtime\cv2" set "PYTHONPATH=%~dp0..\.runtime"
set "run=%RANDOM%_%RANDOM%"
"%runtime%" -B rehearsal.py basic --repeat 5 --out "..\.runtime\results\%run%\basic.json"
set "basic=%errorlevel%"
"%runtime%" -B rehearsal.py team --repeat 5 --out "..\.runtime\results\%run%\team.json"
set "team=%errorlevel%"
echo Reports: %CD%\..\.runtime\results\%run%
echo Exit codes: basic=%basic% team=%team% (0 = passed)
popd
if not "%basic%%team%"=="00" (
    pause
    exit /b 1
)
if /i not "%~1"=="--quiet" pause
exit /b 0
