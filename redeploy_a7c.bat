@echo off
rem ============================================================
rem  Sony a7C (ILCE-7C, FW 2.00) - quick RAM redeploy
rem  Runs release\beta-stage1-ram\deploy_a7c_beta.py (upstream tool, unchanged).
rem
rem  Usage:
rem    redeploy_a7c.bat           deploy to the camera (asks first)
rem    redeploy_a7c.bat verify    offline check only, camera NOT touched
rem    redeploy_a7c.bat check     read-only camera check (no writes)
rem
rem  Everything is RAM only (/tmp_bt). Battery out 30 s = stock again.
rem  You must run this after EVERY power-off.
rem ============================================================
setlocal
chcp 65001 >nul
set PYTHONUTF8=1
set PYTHONIOENCODING=utf-8
cd /d "%~dp0release\beta-stage1-ram" || (echo Cannot find release\beta-stage1-ram & pause & exit /b 1)

set MODE=%~1
if "%MODE%"=="" set MODE=deploy
if /i not "%MODE%"=="deploy" if /i not "%MODE%"=="verify" if /i not "%MODE%"=="check" (
  echo Unknown option "%MODE%". Use: deploy ^| verify ^| check
  exit /b 2
)

rem --- Python ---
where python >nul 2>nul || (echo Python 3.10+ not found in PATH. Install it first. & pause & exit /b 1)

rem --- private venv next to the deployer (created once, needs internet the first time) ---
if not exist ".venv\Scripts\python.exe" (
  echo [setup] Creating Python environment in release\beta-stage1-ram\.venv ...
  python -m venv .venv || (echo venv failed & pause & exit /b 1)
  ".venv\Scripts\python.exe" -m pip install -q -r requirements.txt || (echo pip install failed & pause & exit /b 1)
)
set PY=.venv\Scripts\python.exe
rem every camera run is also saved to redeploy_last.log (next to this .bat)
set LOG=%~dp0redeploy_last.log

echo.
echo [1/2] Offline payload check (no camera) ...
%PY% -I -B -W ignore deploy_a7c_beta.py --mode verify-local || (echo Offline check FAILED. Do not continue. & pause & exit /b 1)
if /i "%MODE%"=="verify" goto :done

if /i "%MODE%"=="check" (
  echo.
  echo [2/2] Read-only camera check ...
  echo   Camera: ON, USB Connection = Mass Storage, plugged in directly.
  pause
  powershell -NoProfile -Command "cmd /c '%PY% -u -I -B -W ignore deploy_a7c_beta.py --mode check-only --usb-backend libusb1 2>&1' | Tee-Object -FilePath '%LOG%'; exit $LASTEXITCODE"
  goto :after
)

echo.
echo ============================================================
echo  About to DEPLOY to the camera (RAM only, nothing written to flash).
echo.
echo  Before you continue:
echo    1. Camera FW must be 2.00 (the tool checks and aborts if not)
echo    2. Camera freshly booted: if it was deployed before, pull the
echo       battery for 30 s first ("hooks already installed" otherwise)
echo    3. Camera ON, USB Connection = Mass Storage, plugged in directly
echo    4. Zadig: libusbK driver on BOTH 054C:0D29 and 054C:0336 (one time)
echo    5. Bluetooth ON in the camera (the /tmp_bt RAM disk needs it)
echo  Takes 30-90 s. Do NOT unplug or touch the camera while it runs.
echo ============================================================
pause
echo.
echo [2/2] Deploying ...
powershell -NoProfile -Command "cmd /c '%PY% -u -I -B -W ignore deploy_a7c_beta.py --mode deploy --usb-backend libusb1 2>&1' | Tee-Object -FilePath '%LOG%'; exit $LASTEXITCODE"

:after
set RC=%ERRORLEVEL%
echo.
echo ------------------------------------------------------------
if "%RC%"=="0" (
  echo  Done. Unplug USB, press MENU, open the Mods tab ^(far right^).
) else (
  echo  Exit code %RC%. Full output saved to redeploy_last.log
  echo  If the log shows INSTALL_RC=0 but then "im.elf PID changed": seen once
  echo  on a real camera where the patch WAS active. Unplug USB and check for
  echo  the Mods tab before retrying. Do not re-run on the same boot.
  echo  Otherwise: unplug, battery out 30 s, boot, replug, run again.
)
echo ------------------------------------------------------------
:done
pause
endlocal
