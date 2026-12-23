@echo off
title Arvox setup
cd /d "%~dp0"
set "LOG=%~dp0setup-log.txt"
set "HOME_DIR=%LOCALAPPDATA%\Arvox"
set "VENV=%HOME_DIR%\venv"
echo started %DATE% %TIME%> "%LOG%"
echo.
echo   ARVOX by Atharv Gupta
echo.
if not exist "%~dp0arvox.py" goto nofile
if not exist "%~dp0ai.py" goto nofile
if exist "%VENV%\ready3.txt" goto run

echo   [1 of 3] Looking for Python...
set "PY=%LOCALAPPDATA%\Programs\Python\Python313\python.exe"
if exist "%PY%" goto found
set "PY=%LOCALAPPDATA%\Programs\Python\Python312\python.exe"
if exist "%PY%" goto found
set "PY=%LOCALAPPDATA%\Programs\Python\Python311\python.exe"
if exist "%PY%" goto found
set "PY=%LOCALAPPDATA%\Programs\Python\Launcher\py.exe"
if exist "%PY%" goto found
set "PY=%SystemRoot%\py.exe"
if exist "%PY%" goto found
goto nopython

:found
echo python: %PY%>> "%LOG%"
"%PY%" -c "import sys, tkinter; print(sys.version)" >> "%LOG%" 2>&1
if errorlevel 1 goto failed

echo   [2 of 3] Making a private folder for Arvox...
if not exist "%HOME_DIR%" mkdir "%HOME_DIR%"
if not exist "%VENV%\Scripts\python.exe" "%PY%" -m venv "%VENV%" >> "%LOG%" 2>&1
if not exist "%VENV%\Scripts\python.exe" goto failed

echo   [3 of 3] Downloading what Arvox needs. Please wait, do not close this window.
"%VENV%\Scripts\python.exe" -m pip install --disable-pip-version-check sounddevice==0.5.6 pynput==1.8.2 keyring==25.7.0 PySide6-Essentials==6.8.3 requests==2.34.2 grpcio==1.86.1 >> "%LOG%" 2>&1
if errorlevel 1 goto failed
"%VENV%\Scripts\python.exe" -c "import sounddevice, pynput.keyboard, keyring, PySide6.QtWidgets, requests, grpc; print('imports ok')" >> "%LOG%" 2>&1
if errorlevel 1 goto failed
echo ok> "%VENV%\ready3.txt"

:run
echo starting app>> "%LOG%"
start "" "%VENV%\Scripts\pythonw.exe" "%~dp0arvox.py"
echo.
echo   Arvox is starting. Look for the Arvox window,
echo   or the small pill at the bottom of your screen.
echo.
pause
exit /b 0

:nofile
echo   arvox.py or ai.py is missing. Keep both in the same folder as this file.
echo missing arvox.py>> "%LOG%"
pause
exit /b 1

:nopython
echo   Python was not found on this PC.
echo python not found>> "%LOG%"
pause
exit /b 1

:failed
echo failed>> "%LOG%"
echo.
echo   Setup did not finish. Here is what happened:
echo.
type "%LOG%"
echo.
pause
exit /b 1
