@echo off
rem Remove the scheduled tasks created by register_task.bat
schtasks /Delete /F /TN "MathHub_Crawl_AM"
schtasks /Delete /F /TN "MathHub_Crawl_PM"
pause
