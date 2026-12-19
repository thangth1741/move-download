@echo off
chcp 65001 >nul
cd /d "%~dp0"

echo ========================================
echo   YT Saver - Tao link HTTPS cong khai
echo ========================================
echo.

where cloudflared >nul 2>&1
if errorlevel 1 (
  if exist "%ProgramFiles(x86)%\cloudflared\cloudflared.exe" (
    set "CF=%ProgramFiles(x86)%\cloudflared\cloudflared.exe"
  ) else if exist "%ProgramFiles%\cloudflared\cloudflared.exe" (
    set "CF=%ProgramFiles%\cloudflared\cloudflared.exe"
  ) else (
    echo [Loi] Chua cai dat cloudflared. Chay: winget install Cloudflare.cloudflared
    pause
    exit /b 1
  )
) else (
  set "CF=cloudflared"
)

echo Dang mo tunnel toi http://127.0.0.1:8000 ...
echo Hay giu cua so nay mo khi muon chia se trang web.
echo.
"%CF%" tunnel --url http://127.0.0.1:8000
pause
