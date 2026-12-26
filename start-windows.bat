@echo off
chcp 65001 >nul
setlocal
cd /d "%~dp0"
echo ============================================
echo  Mahjong Copilot - start game (Windows)
echo ============================================
echo.
if not exist .venv\Scripts\python.exe (
  echo Not installed yet. Please double-click install-windows.bat
  echo once first, then use this start script every time.
  pause
  exit /b 1
)
echo Starting. The game page will open in your browser.
echo Copilot is detected automatically: if it is not connected,
echo the Copilot options in the page are greyed out.
echo Keep this window open while playing. Close it to stop the game.
echo.
start "" cmd /c "timeout /t 3 >nul & start http://127.0.0.1:8765/"
.venv\Scripts\python.exe bridge.py
pause
