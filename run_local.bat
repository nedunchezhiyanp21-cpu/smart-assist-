@echo off
setlocal EnableDelayedExpansion
title XGroupOfTech Smart Assist - Local Launcher
cd /d "%~dp0"

echo ==================================================================
echo      XGROUPOFTECH SMART ASSIST - LOCAL SYSTEM CHECK ^& LAUNCHER
echo ==================================================================
echo.

:: 1. Detect Python (python or py)
set "PY_CMD="
where python >nul 2>&1
if %errorlevel%==0 (
    python -c "import sys" >nul 2>&1
    if !errorlevel!==0 set "PY_CMD=python"
)

if not defined PY_CMD (
    where py >nul 2>&1
    if %errorlevel%==0 (
        py -3 -c "import sys" >nul 2>&1
        if !errorlevel!==0 set "PY_CMD=py -3"
    )
)

if not defined PY_CMD (
    echo [MISSING] Python is not installed or not in PATH.
    where winget >nul 2>&1
    if %errorlevel%==0 (
        echo [SETUP] Installing Python 3.11 via winget...
        winget install -e --id Python.Python.3.11 --accept-package-agreements --accept-source-agreements
        echo.
        echo Python installed. Please close and double-click run_local.bat again.
    ) else (
        echo Please install Python 3.10+ from https://www.python.org/downloads/
        echo Make sure to check "Add Python to PATH" during installation.
    )
    pause
    exit /b 1
)

for /f "delims=" %%v in ('%PY_CMD% -c "import sys; print(sys.version.split()[0])"') do set "PY_VER=%%v"
echo [OK] Python %PY_VER% detected (%PY_CMD%).

:: 2. Fast Check of All Required Python Modules
echo [CHECK] Verifying required Python modules...
%PY_CMD% -c "import importlib.util, sys; mods=['flask','flask_cors','cv2','numpy','PIL','requests','edge_tts','waitress','google.genai','dotenv','speech_recognition','onnxruntime','rapidocr_onnxruntime']; check=lambda x: (importlib.util.find_spec(x) is not None) if ('.' not in x or importlib.util.find_spec(x.split('.')[0]) is not None) else False; missing=[m for m in mods if not check(m)]; sys.exit(1 if missing else 0)" >nul 2>&1

if %errorlevel%==0 (
    echo [OK] All required Python modules are already installed!
) else (
    echo [DOWNLOAD] Some modules are missing. Installing from requirements.txt...
    %PY_CMD% -m pip install --upgrade pip
    %PY_CMD% -m pip install -r requirements.txt
    if !errorlevel! neq 0 (
        echo [ERROR] Failed to install dependencies from requirements.txt.
        echo Check your internet connection and try again.
        pause
        exit /b 1
    )
    echo [VERIFY] Re-checking modules after installation...
    %PY_CMD% -c "import importlib.util, sys; mods=['flask','flask_cors','cv2','numpy','PIL','requests','edge_tts','waitress','google.genai','dotenv','speech_recognition','onnxruntime','rapidocr_onnxruntime']; check=lambda x: (importlib.util.find_spec(x) is not None) if ('.' not in x or importlib.util.find_spec(x.split('.')[0]) is not None) else False; missing=[m for m in mods if not check(m)]; print('Missing:', missing) if missing else None; sys.exit(1 if missing else 0)"
    if !errorlevel! neq 0 (
        echo [ERROR] Some modules are still missing.
        pause
        exit /b 1
    )
    echo [OK] All dependencies downloaded and verified!
)

:: 3. Ensure Required Directories & Config Files Exist
if not exist "static\audio_cache" (
    mkdir "static\audio_cache"
    echo [OK] Created static\audio_cache directory.
)

if not exist ".env" (
    echo [SETUP] Creating default .env configuration file...
    (
        echo PORT=5000
        echo HOST=0.0.0.0
        echo DEBUG=False
        echo SOS_MOCK_MODE=true
        echo SOS_PHONE_NUMBER=+919092175827
        echo TEXTBEE_API_KEY=
        echo TEXTBEE_DEVICE_ID=
        echo TEXTBEE_BASE_URL=https://api.textbee.dev/api/v1
        echo GEMINI_API_KEY=
        echo GEMINI_MODEL=gemini-3.5-flash-lite
    ) > ".env"
    echo [NOTE] Default .env created. Add your GEMINI_API_KEY / TEXTBEE_API_KEY inside .env.
) else (
    echo [OK] .env configuration found.
)

:: 4. Verify Pre-Trained AI ONNX Models
set "MISSING_MODELS=0"
for %%m in (yolov8n_currency_best.onnx yolov5m.onnx yolov5s.onnx yolov8s-worldv2.onnx) do (
    if not exist "models\%%m" (
        echo [WARNING] Model missing: models\%%m
        set /a MISSING_MODELS+=1
    )
)
if "!MISSING_MODELS!"=="0" (
    echo [OK] All 4 AI ONNX models verified in models\.
)

:: 5. Check if Port 5000 is Already Running
netstat -ano 2>nul | findstr /R /C:":5000 .*LISTENING" >nul 2>&1
if %errorlevel%==0 (
    echo.
    echo [INFO] XGroupOfTech Smart Assist is ALREADY running on http://127.0.0.1:5000
    start "" "http://127.0.0.1:5000"
    echo Opening browser to http://127.0.0.1:5000 ...
    pause
    exit /b 0
)

:: 6. Launch App and Open Browser
echo.
echo ==================================================================
echo   ALL CHECKS PASSED - STARTING LOCAL SERVER ON PORT 5000
echo   URL: http://127.0.0.1:5000
echo ==================================================================
echo.

start "" /min cmd /c "ping -n 4 127.0.0.1 >nul & start http://127.0.0.1:5000"
%PY_CMD% app.py

echo.
echo Server stopped.
pause
