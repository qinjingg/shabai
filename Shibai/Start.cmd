@echo off
setlocal
pushd "%~dp0" || exit /b 1
chcp 65001 >nul
set "QT_PLUGIN_PATH="
set "QT_QPA_PLATFORM_PLUGIN_PATH="
set "QT_QPA_PLATFORM=windows"
set "PATH=%CD%\runtime;%SystemRoot%\System32;%SystemRoot%"
runtime\python.exe -X utf8 -u app.py
if errorlevel 1 pause
popd
