@echo off
setlocal
cd /d "%~dp0"

where py >nul 2>nul
if not errorlevel 1 (
    py "%~dp0project_manager.py"
    pause
    exit /b %errorlevel%
)

where python >nul 2>nul
if not errorlevel 1 (
    python "%~dp0project_manager.py"
    pause
    exit /b %errorlevel%
)

if exist "%~dp0project_manager.py" (
    start "" /wait "%~dp0project_manager.py"
    exit /b %errorlevel%
)

echo project_manager.py was not found.
pause
exit /b 1
