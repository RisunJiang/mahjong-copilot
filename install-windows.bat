@echo off
chcp 65001 >nul
setlocal EnableDelayedExpansion
cd /d "%~dp0"
echo ============================================
echo  Mahjong Copilot - one-click setup (Windows)
echo ============================================
echo.

rem --- 1. Find Python 3.11+ (py launcher, PATH, or known install folders) ---
call :find_python
if not defined PYTHON_EXE goto install_python
"%PYTHON_EXE%" -c "import sys; raise SystemExit(0 if sys.version_info>=(3,11) else 1)" >nul 2>nul
if !errorlevel!==0 goto have_python
echo Found Python but it is older than 3.11. Installing Python 3.12...

:install_python
echo Python 3.11+ not found. Installing via winget...
echo (winget is the official Windows package manager, built into Windows 10/11)
winget install -e --id Python.Python.3.12 --accept-source-agreements --accept-package-agreements
if !errorlevel! neq 0 goto manual_install
echo.
echo Python installed. Looking for it in the usual install folders...
rem The current window does not see the new PATH yet, so search by full path.
call :find_python
if not defined PYTHON_EXE goto need_rerun
"%PYTHON_EXE%" -c "import sys; raise SystemExit(0 if sys.version_info>=(3,11) else 1)" >nul 2>nul
if !errorlevel! neq 0 goto need_rerun
goto have_python

:manual_install
echo.
echo Automatic install failed. Please install Python manually:
echo   1. Open https://www.python.org/downloads/
echo   2. Download Python 3.12 and run the installer
echo   3. IMPORTANT: tick "Add python.exe to PATH" on the first screen
echo   4. Then double-click this script again
pause
exit /b 1

:need_rerun
echo.
echo Python was installed, but this window cannot find it yet.
echo Close this window and double-click install-windows.bat again.
pause
exit /b 1

:have_python
for /f "delims=" %%v in ('"%PYTHON_EXE%" --version') do echo Found: %%v
echo Python path: %PYTHON_EXE%
echo.

rem --- 2. Create virtual environment ---
if exist .venv\Scripts\python.exe goto venv_ok
if exist .venv (
  echo Found an incomplete .venv from a failed run. Removing it...
  rmdir /s /q .venv
)
echo Creating virtual environment .venv ...
"%PYTHON_EXE%" -m venv .venv
if !errorlevel! neq 0 goto venv_failed
if not exist .venv\Scripts\python.exe goto venv_failed
goto venv_ok

:venv_failed
echo.
echo Failed to create .venv. See the error above.
pause
exit /b 1

:venv_ok
echo Virtual environment .venv is ready.
echo.

rem --- 3. Install Copilot SDK (optional, for real Copilot mode) ---
rem Note: no pip self-upgrade here. The venv pip is new enough, and
rem upgrading it only adds a large download that can fail on bad networks.
set /p INSTALL_SDK="Install GitHub Copilot SDK for real Copilot mode? [Y/N] "
if /i not "%INSTALL_SDK%"=="Y" goto start_bridge
.venv\Scripts\python.exe -m pip install github-copilot-sdk
if !errorlevel! neq 0 goto sdk_failed
echo Checking for a manually downloaded runtime package in this folder...
.venv\Scripts\python.exe install_runtime_local.py
if !errorlevel!==0 goto sdk_ok
echo Downloading Copilot runtime (about 100 MB from GitHub)...
.venv\Scripts\python.exe -m copilot download-runtime
if !errorlevel!==0 goto sdk_ok
echo Runtime download failed (usually a network cut). Retrying once...
.venv\Scripts\python.exe -m copilot download-runtime
if !errorlevel! neq 0 goto runtime_failed

:sdk_ok
echo.
echo SDK and runtime installed.
set REAL_MODE=0
call :find_copilot
if defined COPILOT_EXE goto cli_ready
echo.
echo Real mode also needs the Copilot CLI once, for login
echo (needs your own Copilot subscription).
set /p INSTALL_CLI="Install Copilot CLI now via winget? [Y/N] "
if /i not "%INSTALL_CLI%"=="Y" goto start_bridge
winget install -e --id GitHub.Copilot --accept-source-agreements --accept-package-agreements
if !errorlevel! neq 0 goto cli_failed
call :find_copilot
if not defined COPILOT_EXE goto cli_not_found
goto cli_ready

:cli_failed
echo.
echo Copilot CLI install failed. You can install it later with:
echo   winget install GitHub.Copilot
echo   copilot login --device-code
echo Mock mode below still works without it.
goto start_bridge

:cli_not_found
echo.
echo Copilot CLI was installed, but this window cannot find it yet.
echo Close this window, open PowerShell, and run:
echo   copilot login --device-code
echo Mock mode below still works without login.
goto start_bridge

:cli_ready
echo Copilot CLI found: %COPILOT_EXE%
set /p LOGIN_NOW="Log in to Copilot now? [Y/n] (n only if you are sure you already logged in) "
if /i "%LOGIN_NOW%"=="N" set REAL_MODE=1
if /i "%LOGIN_NOW%"=="N" goto start_bridge
echo.
echo Logging in now. Follow the on-screen code in your browser.
"%COPILOT_EXE%" login --device-code
set LOGIN_RC=!errorlevel!
if %LOGIN_RC%==0 set REAL_MODE=1
if %LOGIN_RC% neq 0 echo Login did not finish. Mock mode below still works; run copilot login --device-code later.
goto start_bridge

:runtime_failed
echo.
echo The SDK package is installed, but the Copilot runtime download
echo did not finish. It is about 100 MB from GitHub, so a slow or
echo cut connection breaks it. Mock mode below still works.
echo To retry later, open a terminal in this folder and run:
echo   .venv\Scripts\python.exe -m copilot download-runtime
echo Or download the .tgz file with your browser from the GitHub
echo release page, put it in this folder, and run install again;
echo the installer will use the local file instead of downloading.
echo If you use a proxy such as v2rayN, turn it on first, or set:
echo   set HTTPS_PROXY=http://127.0.0.1:10809
echo (10809 is the usual v2rayN HTTP proxy port; check yours.)
goto start_bridge

:sdk_failed
echo.
echo SDK install FAILED. See the error above.
echo Mock mode below still works without the SDK.
echo You can run this script again later to retry the SDK install.

rem --- 4. Start the bridge (real mode if login done, else mock) ---
:start_bridge
echo.
if "%REAL_MODE%"=="1" goto start_real
echo Starting mahjong bridge in MOCK mode (no Copilot account needed).
echo Open this address in your browser:  http://127.0.0.1:8765/
echo Keep this window open while playing. Press Ctrl+C to stop.
echo Next time just double-click start-windows.bat, no install needed.
echo.
.venv\Scripts\python.exe bridge.py --mock
goto bridge_done

:start_real
echo Starting mahjong bridge in REAL Copilot mode.
echo Open this address in your browser:  http://127.0.0.1:8765/
echo Keep this window open while playing. Press Ctrl+C to stop.
echo Next time just double-click start-windows.bat, no install needed.
echo.
.venv\Scripts\python.exe bridge.py

:bridge_done
if !errorlevel! neq 0 echo Bridge stopped with an error. See the message above.
pause
exit /b 0

rem ============================================================
rem Subroutine: set PYTHON_EXE to a real python.exe path, or
rem leave it undefined. Tries the py launcher, then python on
rem PATH, then the usual per-user / all-users install folders
rem (needed right after a winget install, before PATH refresh).
rem ============================================================
:find_python
set "PYTHON_EXE="
for /f "delims=" %%p in ('py -3 -c "import sys;print(sys.executable)" 2^>nul') do set "PYTHON_EXE=%%p"
if defined PYTHON_EXE goto :eof
for /f "delims=" %%p in ('python -c "import sys;print(sys.executable)" 2^>nul') do set "PYTHON_EXE=%%p"
if defined PYTHON_EXE goto :eof
for %%d in ("%LocalAppData%\Programs\Python\Python314" "%LocalAppData%\Programs\Python\Python313" "%LocalAppData%\Programs\Python\Python312" "%LocalAppData%\Programs\Python\Python311" "C:\Program Files\Python314" "C:\Program Files\Python313" "C:\Program Files\Python312" "C:\Program Files\Python311") do (
  if not defined PYTHON_EXE if exist "%%~d\python.exe" set "PYTHON_EXE=%%~d\python.exe"
)
goto :eof

rem ============================================================
rem Subroutine: set COPILOT_EXE to the Copilot CLI path, or
rem leave it undefined. Tries PATH, then the known install
rem folders: the MSI installs to %LocalAppData%\GitHubCopilotCLI,
rem portable WinGet packages land in WinGet\Packages\GitHub.Copilot_*,
rem and WinGet links live in WinGet\Links. Needed right after a
rem winget install, before this window sees the refreshed PATH.
rem ============================================================
:find_copilot
set "COPILOT_EXE="
for /f "delims=" %%p in ('where copilot 2^>nul') do if not defined COPILOT_EXE set "COPILOT_EXE=%%p"
if defined COPILOT_EXE goto :eof
if exist "%LocalAppData%\GitHubCopilotCLI\copilot.exe" set "COPILOT_EXE=%LocalAppData%\GitHubCopilotCLI\copilot.exe"
if defined COPILOT_EXE goto :eof
if exist "%LocalAppData%\Microsoft\WinGet\Links\copilot.exe" set "COPILOT_EXE=%LocalAppData%\Microsoft\WinGet\Links\copilot.exe"
if defined COPILOT_EXE goto :eof
for /d %%d in ("%LocalAppData%\Microsoft\WinGet\Packages\GitHub.Copilot_*") do if not defined COPILOT_EXE if exist "%%d\copilot.exe" set "COPILOT_EXE=%%d\copilot.exe"
goto :eof
