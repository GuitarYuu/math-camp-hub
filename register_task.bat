@echo off
rem Register Windows scheduled tasks that run the crawler every day at 08:30 and 18:00,
rem so new notices are collected even when the website is not running.
rem Double-click to run. To remove:  unregister_task.bat
setlocal
cd /d "%~dp0"
if not exist data mkdir data
for /f "delims=" %%i in ('python -c "import sys;print(sys.executable)"') do set PY=%%i
if not defined PY (
  echo [ERROR] Python not found in PATH.
  pause & exit /b 1
)
echo Using Python: %PY%
set LOG=%~dp0data\crawl.log
schtasks /Create /F /TN "MathHub_Crawl_AM" /SC DAILY /ST 08:30 /TR "cmd /c \"\"%PY%\" \"%~dp0crawl.py\" >> \"%LOG%\" 2>&1\""
schtasks /Create /F /TN "MathHub_Crawl_PM" /SC DAILY /ST 18:00 /TR "cmd /c \"\"%PY%\" \"%~dp0crawl.py\" >> \"%LOG%\" 2>&1\""
echo.
echo Done. Edit the times in Task Scheduler (taskschd.msc) if needed.
echo Tip: start the website with  python run.py --no-schedule  to avoid double crawling.
pause
