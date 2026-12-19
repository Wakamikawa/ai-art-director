@echo off
setlocal
pushd "%~dp0backend"
if errorlevel 1 (
    echo [ERROR] backend directory not found.
    pause
    exit /b 1
)
if not exist ".venv\Scripts\python.exe" (
    echo [ERROR] backend\.venv not found. Please install dependencies first.
    popd
    pause
    exit /b 1
)
if not "%~1"=="" (
    ".venv\Scripts\python.exe" desktop.py %*
    set "EC=%ERRORLEVEL%"
    popd
    exit /b %EC%
)
start "" ".venv\Scripts\pythonw.exe" desktop.py
popd
exit /b 0
