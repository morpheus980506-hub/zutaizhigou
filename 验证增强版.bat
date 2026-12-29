@echo off
setlocal
chcp 65001 >nul
cd /d "%~dp0"
set "PYTHONUTF8=1"
set "PYTHONIOENCODING=utf-8"
"%~dp0runtime\python\python.exe" "%~dp0scripts\verify_all.py"
set "ZC_EXIT=%ERRORLEVEL%"
if "%ZC_EXIT%"=="0" (echo All local checks passed. See docs\verification.) else (echo Verification failed. See docs\verification.)
if not "%ZC_NO_PAUSE%"=="1" pause
exit /b %ZC_EXIT%
