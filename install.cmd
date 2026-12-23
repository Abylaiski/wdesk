@echo off
REM Zero-friction installer wrapper that bypasses Windows PowerShell Restricted ExecutionPolicy.
powershell.exe -NoProfile -ExecutionPolicy Bypass -File "%~dp0install.ps1" %*
exit /b %ERRORLEVEL%
