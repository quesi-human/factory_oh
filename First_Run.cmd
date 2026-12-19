@echo off
setlocal
pushd "%~dp0"
set "PYTHONUTF8=1"
set "runtime=py -3.12"
py -3.12 -V >nul 2>&1
if errorlevel 1 set "runtime=python"
%runtime% -c "import sys,struct;sys.exit(0 if sys.version_info[:2]==(3,12) and struct.calcsize('P')==8 else 1)"
if errorlevel 1 goto needpython
if not exist ".local_model\TRANSFER.sha256" goto gitonly
%runtime% -B status_hub\transfer.py verify
if errorlevel 1 goto failed
goto install
:gitonly
echo Git-only mode. Python packages require internet. Field models not checked.
:install
%runtime% -B status_hub\transfer.py pc
if errorlevel 1 goto failed
%runtime% -B status_hub\transfer.py bench
if errorlevel 1 goto failed
echo READY - See START_HERE.html, section 3. No hardware started.
popd
pause
exit /b 0
:needpython
echo Install Python 3.12 x64 with pip and Tcl/Tk. See START_HERE.html.
goto failed
:failed
echo STOP - Review errors above. See START_HERE.html.
popd
pause
exit /b 1
