@echo off
REM ========================================================================
REM  FACE RECOGNITION ATTENDANCE SYSTEM - ONE-CLICK STARTER
REM  Run this file to start the application on ANY Windows PC
REM ========================================================================

title Face Recognition Attendance System - Starting...
color 0A

echo.
echo ========================================================================
echo   FACE RECOGNITION ATTENDANCE SYSTEM
echo ========================================================================
echo.

REM Change to script directory
cd /d "%~dp0"

REM Check if Python is installed
echo [1/5] Checking Python installation...
python --version >nul 2>&1
if errorlevel 1 (
    color 0C
    echo ERROR: Python is not installed or not in PATH
    echo.
    echo Please install Python 3.8+ from: https://www.python.org/downloads/
    echo Make sure to check "Add Python to PATH" during installation
    echo.
    pause
    exit /b 1
)
python --version
echo.

REM Check/Install dependencies
echo [2/5] Checking dependencies...
if not exist ".venv" (
    echo Creating virtual environment...
    python -m venv .venv
    if errorlevel 1 (
        color 0C
        echo ERROR: Failed to create virtual environment
        pause
        exit /b 1
    )
)

call .venv\Scripts\activate.bat
if errorlevel 1 (
    color 0C
    echo ERROR: Failed to activate virtual environment
    pause
    exit /b 1
)

echo Installing/Updating packages (this may take a minute)...
python -m pip install --upgrade pip setuptools wheel >nul 2>&1
pip install -r requirements.txt >nul 2>&1
if errorlevel 1 (
    echo WARNING: Some packages may have failed to install
    echo Continuing anyway...
)
echo Dependencies ready!
echo.

REM Download face recognition models if missing
echo [3/5] Checking face recognition models...
if not exist "models\dlib_face_recognition_resnet_model_v1.dat" (
    echo Downloading required AI models...
    python scripts\download_dlib_models.py
    if errorlevel 1 (
        color 0C
        echo ERROR: Failed to download AI models
        pause
        exit /b 1
    )
)
echo Models ready!
echo.

REM Initialize database
echo [4/5] Initializing database...
if not exist "storage\fras.db" (
    echo Creating database for first time...
    python scripts\init_db.py >nul 2>&1
)
echo Database ready!
echo.

REM Kill any existing server on port 8000
echo [5/5] Starting server...
for /f "tokens=5" %%a in ('netstat -ano ^| findstr :8000 ^| findstr LISTENING') do (
    echo Stopping existing server on port 8000...
    taskkill /F /PID %%a >nul 2>&1
)

REM Start the server
echo.
color 0B
echo ========================================================================
echo   SERVER STARTING...
echo ========================================================================
echo.
echo   Application URL: http://localhost:8000/app/
echo.
echo   Default Admin Credentials:
echo   Email: admin@local
echo   Password: Admin@123
echo.
echo ========================================================================
echo   Press Ctrl+C to stop the server
echo ========================================================================
echo.

REM Start server and open browser
start "" http://localhost:8000/app/
python run_api.py

REM If server stops
color 0E
echo.
echo Server stopped.
pause
