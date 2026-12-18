@echo off
setlocal
pushd "%~dp0"
set "runtime=%USERPROFILE%\.cache\codex-runtimes\codex-primary-runtime\dependencies\python\python.exe"
if not exist "%runtime%" set "runtime=python"
"%runtime%" -B -c "from build_kit import build,ROOT;from datetime import datetime;host=input('Pi LAN IPv4: ').strip();out=ROOT.parent/'.local_model'/('Port_'+datetime.now().strftime('%%Y%%m%%d_%%H%%M%%S'));build(out/'01_bench',host,models=False);build(out/'02_field',host,profile='field');print(out)"
if errorlevel 1 echo Build failed. Check the IP, disk space, and original model ZIP.
popd
pause
endlocal
