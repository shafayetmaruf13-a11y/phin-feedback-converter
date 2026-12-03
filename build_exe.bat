@echo off
rem Builds share\FeedbackBridge (.exe + your settings), which colleagues can run
rem without installing Python. Run this on your own computer, not theirs.
cd /d "%~dp0"

tasklist /fi "imagename eq FeedbackBridge.exe" | "%SystemRoot%\System32\find.exe" /i "FeedbackBridge" >nul
if %errorlevel%==0 (
    echo FeedbackBridge is running. Close its black window, then build again.
    goto :error
)

echo Installing build tools...
python -m pip install --quiet -r requirements-build.txt
if errorlevel 1 goto :error

echo Running tests...
python -m pip install --quiet -r requirements-dev.txt
if errorlevel 1 goto :error
python -m pytest -q
if errorlevel 1 (
    echo Tests failed - not building.
    goto :error
)

echo Drawing the icon and version details...
python "%~dp0tools\make_build_assets.py" "%~dp0build"
if errorlevel 1 goto :error

echo Building the .exe...
python -m PyInstaller --noconfirm --clean --onefile --console ^
    --name "FeedbackBridge" ^
    --icon "%~dp0build\app.ico" ^
    --version-file "%~dp0build\version_info.txt" ^
    --add-data "%~dp0templates;templates" ^
    --add-data "%~dp0static;static" ^
    --add-data "%~dp0config\settings.example.json;config" ^
    --distpath "%~dp0build\out" --workpath "%~dp0build" --specpath "%~dp0build" ^
    "%~dp0app.py"
if errorlevel 1 goto :error

rem The bare .exe stays in build\out: run on its own it would make blank
rem settings with a different ID secret, so only the share folder is offered.
rem Ready-to-share folder: the .exe, instructions and YOUR settings.json
rem (everyone must share the same ID secret), plus a zip of it.
set "SHARE=%~dp0share\FeedbackBridge"
if not exist "%~dp0config\settings.json" (
    echo No config\settings.json yet - run the app once and fill in Settings, then build again.
    goto :error
)
if exist "%~dp0share" rmdir /s /q "%~dp0share"
mkdir "%SHARE%\config"
copy /y "%~dp0build\out\FeedbackBridge.exe" "%SHARE%\" >nul
copy /y "%~dp0HOW_TO_USE.txt" "%SHARE%\" >nul
copy /y "%~dp0config\settings.json" "%SHARE%\config\settings.json" >nul
powershell -NoProfile -Command "Compress-Archive -Path '%SHARE%' -DestinationPath '%~dp0share\FeedbackBridge.zip' -Force"
if errorlevel 1 goto :error

echo.
echo Done. To share with colleagues, send them either:
echo   share\FeedbackBridge.zip
echo   or the folder share\FeedbackBridge
echo They contain your settings.json and its ID secret, so share them privately.
pause
exit /b 0

:error
echo.
echo Build failed - see the messages above.
pause
exit /b 1
