@echo off
setlocal
chcp 65001 >nul
cd /d "%~dp0"
set "PYTHONUTF8=1"
set "PYTHONIOENCODING=utf-8"
set "ZC_PORT=8770"
if not "%~1"=="" set "ZC_PORT=%~1"
set "TASK_PY=%~dp0runtime\python\python.exe"
set "TASK_PY_ARGS="
if exist "%TASK_PY%" goto python_ready
where py >nul 2>nul
if errorlevel 1 goto try_python
py -3 -c "import sys; raise SystemExit(sys.version_info < (3,10))" >nul 2>nul
if errorlevel 1 goto try_python
set "TASK_PY=py"
set "TASK_PY_ARGS=-3"
goto python_ready
:try_python
where python >nul 2>nul
if errorlevel 1 goto missing_python
python -c "import sys; raise SystemExit(sys.version_info < (3,10))" >nul 2>nul
if errorlevel 1 goto missing_python
set "TASK_PY=python"
:python_ready
echo Zutaizhigou - Local Workbench
echo Open: http://127.0.0.1:%ZC_PORT%/
echo Keep this window open. Close it to stop the server.
if "%ZC_NO_OPEN%"=="1" goto no_browser
"%TASK_PY%" %TASK_PY_ARGS% "%~dp0server.py" --host 127.0.0.1 --port "%ZC_PORT%" --open
goto finished
:no_browser
"%TASK_PY%" %TASK_PY_ARGS% "%~dp0server.py" --host 127.0.0.1 --port "%ZC_PORT%"
:finished
set "ZC_EXIT=%ERRORLEVEL%"
if "%ZC_EXIT%"=="0" exit /b 0
echo.
echo Startup failed. Read the error above; try start.bat 8780 if the port is occupied.
if not "%ZC_NO_PAUSE%"=="1" pause
exit /b %ZC_EXIT%
:missing_python
echo Python 3.10 or later is required. Extract the portable package or install Python.
echo Do not open web/index.html directly.
if not "%ZC_NO_PAUSE%"=="1" pause
exit /b 1
