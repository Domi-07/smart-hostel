@echo off
setlocal
if not exist "%~dp0.venv\Scripts\python.exe" (
    echo Project Python was not found in .venv. See README.md for setup instructions.
    exit /b 1
)
pushd "%~dp0" || exit /b 1
"%~dp0.venv\Scripts\python.exe" "%~dp0run.py" %*
set "server_exit=%errorlevel%"
popd
exit /b %server_exit%
