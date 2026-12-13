@echo off
setlocal
pushd "%~dp0"
if exist ".venv\Scripts\python.exe" (
    ".venv\Scripts\python.exe" main.py %*
) else (
    py -3.11 main.py %*
)
set "exitcode=%errorlevel%"
popd
if not "%exitcode%"=="0" pause
exit /b %exitcode%
