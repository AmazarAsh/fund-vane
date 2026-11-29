@echo off
rem Start the local server: opens the dashboard where you can manage everything.
rem Keep this window open; closing it (or Ctrl+C) stops the server.
"%~dp0.venv\Scripts\python.exe" -X utf8 -u "%~dp0review.py" serve %*
if errorlevel 1 pause
