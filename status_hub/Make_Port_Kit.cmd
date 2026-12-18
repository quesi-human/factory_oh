@echo off
setlocal
pushd "%~dp0"
set "runtime=%USERPROFILE%\.cache\codex-runtimes\codex-primary-runtime\dependencies\python\python.exe"
if not exist "%runtime%" set "runtime=python"
"%runtime%" -B -c "from build_kit import build,ROOT;from test_field import check_kit;from datetime import datetime;host=input('Pi LAN IPv4: ').strip();out=ROOT.parent/'.local_model'/('Port_'+datetime.now().strftime('%%Y%%m%%d_%%H%%M%%S'));build(out/'01_bench',host,models=False);check_kit(out/'01_bench');build(out/'02_field',host,profile='field');print(out)"
set "result=%errorlevel%"
if not "%result%"=="0" echo Build or rehearsal failed. Check the messages above.
popd
pause
endlocal & exit /b %result%
