@echo off
setlocal
chcp 65001 >nul
cd /d "%~dp0"
set "PYTHONUTF8=1"
set "PYTHONIOENCODING=utf-8"
if exist "%~dp0runtime\python\python.exe" goto bundled
where py >nul 2>nul
if errorlevel 1 goto system_python
py -3 "%~dp0scripts\lab.py" start
goto finished
:bundled
"%~dp0runtime\python\python.exe" "%~dp0scripts\lab.py" start
goto finished
:system_python
python "%~dp0scripts\lab.py" start
:finished
set "ZC_LAB_EXIT=%ERRORLEVEL%"
if not "%ZC_LAB_EXIT%"=="0" if not "%ZC_NO_PAUSE%"=="1" pause
exit /b %ZC_LAB_EXIT%
