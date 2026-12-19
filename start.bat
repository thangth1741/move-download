@echo off
chcp 65001 >nul
cd /d "%~dp0"

echo ========================================
echo   YT Saver - Tai video YouTube cuc bo
echo ========================================
echo.

python --version >nul 2>&1
if errorlevel 1 (
  echo [Loi] Khong tim thay Python trong PATH. Vui long cai dat Python 3.10+.
  pause
  exit /b 1
)

python -c "import fastapi, uvicorn, yt_dlp" >nul 2>&1
if errorlevel 1 (
  echo Dang cai dat thu vien can thiet...
  python -m pip install -r requirements.txt
  if errorlevel 1 (
    echo [Loi] Cai dat thu vien that bai.
    pause
    exit /b 1
  )
)

python run.py
pause
