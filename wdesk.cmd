@echo off
setlocal enabledelayedexpansion

set "PY_EXE="

REM 1. Try 'python' on PATH, skipping the Microsoft Store App Execution Alias stub
for /f "delims=" %%P in ('where python 2^>nul') do (
    echo %%P | findstr /i "\\Microsoft\\WindowsApps\\" >nul
    if errorlevel 1 (
        if not defined PY_EXE set "PY_EXE=%%P"
    )
)

REM 2. Fallback to Windows Python Launcher (py -3)
if not defined PY_EXE (
    for /f "delims=" %%P in ('py -3 -c "import sys; print(sys.executable)" 2^>nul') do (
        if not defined PY_EXE set "PY_EXE=%%P"
    )
)

REM 3. Fallback to standard Windows per-user Python install directories
if not defined PY_EXE (
    for /d %%D in ("%LOCALAPPDATA%\Programs\Python\Python3*") do (
        if exist "%%D\python.exe" set "PY_EXE=%%D\python.exe"
    )
)

if not defined PY_EXE (
    echo [wdesk] Error: Python 3.10+ not found ^(only Microsoft Store stub or missing^).
    echo Install Python from https://python.org and retry.
    exit /b 1
)

"%PY_EXE%" -u "%~dp0cli\wdesk.py" %*
exit /b %ERRORLEVEL%
