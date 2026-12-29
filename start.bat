@echo off
setlocal
chcp 65001 >nul
cd /d "%~dp0"
set "PYTHONUTF8=1"
set "PYTHONIOENCODING=utf-8"
set "ZC_PORT=8770"
if not "%~1"=="" set "ZC_PORT=%~1"
set "TASK_PY=%~dp0runtime\python\python.exe"
if not exist "%TASK_PY%" goto missing_runtime
echo Zutaizhigou v1.0.0 - Local Enhanced Edition
echo Open: http://127.0.0.1:%ZC_PORT%/
echo Keep this window open. Close it to stop the server.
if "%ZC_NO_OPEN%"=="1" goto no_browser
"%TASK_PY%" "%~dp0server.py" --host 127.0.0.1 --port %ZC_PORT% --open
goto finished
:no_browser
"%TASK_PY%" "%~dp0server.py" --host 127.0.0.1 --port %ZC_PORT%
:finished
set "ZC_EXIT=%ERRORLEVEL%"
if "%ZC_EXIT%"=="0" exit /b 0
echo.
echo Startup failed. Check the error above.
echo If the port is occupied, try: start.bat 8780
if not "%ZC_NO_PAUSE%"=="1" pause
exit /b %ZC_EXIT%
:missing_runtime
echo Missing runtime\python\python.exe - extract the entire package first.
if not "%ZC_NO_PAUSE%"=="1" pause
exit /b 1
