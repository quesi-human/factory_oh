@echo off
setlocal
pushd "%~dp0"
set "runtime=%USERPROFILE%\.cache\codex-runtimes\codex-primary-runtime\dependencies\python\python.exe"
if exist "%runtime%" (
    "%runtime%" -B drive_window.py
) else (
    py -3 -c "import tkinter" >nul 2>&1
    if errorlevel 1 (
        python -B drive_window.py
    ) else (
        py -3 -B drive_window.py
    )
)
if errorlevel 1 (
    echo Check Python 3.10+ and Tkinter.
    pause
)
popd
endlocal
