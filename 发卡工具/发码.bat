@echo off
set "PY=%~dp0..\Shibai\runtime\python.exe"
if not exist "%PY%" set "PY=python"
"%PY%" "%~dp0issue.py"
echo.
pause