@echo off
rem Starts the FeedbackBridge and opens it in the default browser.
rem Close this window (or press Ctrl+C) to stop the app.
title FeedbackBridge
cd /d "%~dp0"

rem Already running? Just open the browser.
netstat -ano | findstr /r /c:"127\.0\.0\.1:5000 .*LISTENING" >nul
if %errorlevel%==0 (
    start "" http://127.0.0.1:5000
    exit /b
)

echo Starting FeedbackBridge at http://127.0.0.1:5000
echo Keep this window open while you use the app. Close it to stop the app.
echo.
rem The app opens the browser itself as soon as it is ready.
python app.py --open-browser
if errorlevel 1 (
    echo.
    echo The app stopped with an error. Check that Python, Flask and openpyxl are installed - see README.md.
    pause
)
