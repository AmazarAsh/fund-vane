@echo off
rem Run the review tool with the project's own Python environment.
rem Double-click = update and open the dashboard. From a terminal: review.cmd <command>.
"%~dp0.venv\Scripts\python.exe" "%~dp0review.py" %*
if errorlevel 1 pause
