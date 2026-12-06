@echo off
rem ============================================================
rem  Sony a7C (ILCE-7C, FW 2.00) - quick RAM redeploy
rem  Runs release\beta-stage1-ram\deploy_a7c_beta.py
rem
rem  Double-click = menu:
rem    1  Check   read-only look at the camera, nothing written
rem    2  Verify  offline self-test, camera not touched
rem    3  Deploy  load the Mods tab into camera RAM
rem    4  Status  is the plugin running right now? (read-only)
rem    5  LUTs    upload luts\*.cube to camera RAM /tmp_bt/ZVC/JERRY.BIN (Deploy does it too)
rem    6  All     Deploy + every prebuilt extra mod (Shutter Sound, Screen Color)
rem               + up to 3 custom shutter sounds from sounds\ (.wav or .bin)
rem  Or from a prompt: redeploy_a7c.bat check ^| verify ^| deploy ^| status ^| lut ^| all
rem
rem  Everything is RAM only (/tmp_bt). Battery out 30 s = stock again.
rem  Deploy again after EVERY power-off.
rem  Each camera run is saved to redeploy_last.log next to this file.
rem ============================================================
setlocal
chcp 65001 >nul
set PYTHONUTF8=1
set PYTHONIOENCODING=utf-8
set "LOG=%~dp0redeploy_last.log"
cd /d "%~dp0release\beta-stage1-ram" || (echo Cannot find release\beta-stage1-ram & pause & exit /b 1)

rem --- Python ---
where python >nul 2>nul || (echo Python 3.10+ not found in PATH. Install it first. & pause & exit /b 1)

rem --- private venv next to the deployer (created once, needs internet the first time) ---
if not exist ".venv\Scripts\python.exe" (
  echo [setup] Creating Python environment in release\beta-stage1-ram\.venv ...
  python -m venv .venv || (echo venv failed & pause & exit /b 1)
  ".venv\Scripts\python.exe" -m pip install -q -r requirements.txt || (echo pip install failed & pause & exit /b 1)
)
set "PY=.venv\Scripts\python.exe"

set "MODE=%~1"
if not "%MODE%"=="" (
  set "ONESHOT=1"
  goto :dispatch
)

:menu
set "MODE="
cls
echo ============================================================
echo   Sony a7C FW 2.00 - Mods tab, RAM only
echo ============================================================
echo.
echo   1  Check    read-only camera check, nothing written
echo   2  Verify   offline self-test, camera not needed
echo   3  Deploy   load the Mods tab into the camera
echo   4  Status   is the Mods plugin running now?
echo   5  LUTs     upload the .cube files in luts\ to the camera
echo   6  All      Deploy + Shutter Sound + Screen Color + sounds\ folder
echo   Q  Quit
echo.
choice /c 123456Q /n /m "Pick 1-6 or Q: "
if errorlevel 7 goto :eof
if errorlevel 6 set "MODE=all"& goto :dispatch
if errorlevel 5 set "MODE=lut"& goto :dispatch
if errorlevel 4 set "MODE=status"& goto :dispatch
if errorlevel 3 set "MODE=deploy"& goto :dispatch
if errorlevel 2 set "MODE=verify"& goto :dispatch
set "MODE=check"

:dispatch
if /i "%MODE%"=="verify" goto :verify
if /i "%MODE%"=="check"  goto :check
if /i "%MODE%"=="deploy" goto :deploy
if /i "%MODE%"=="status" goto :status
if /i "%MODE%"=="lut"    goto :lut
if /i "%MODE%"=="all"    goto :all
echo Unknown option "%MODE%". Use: check ^| verify ^| deploy ^| status ^| lut ^| all
exit /b 2

:offline
echo.
echo [offline] Payload self-test, no camera ...
"%PY%" -I -B -W ignore deploy_a7c_beta.py --mode verify-local
exit /b %ERRORLEVEL%

:verify
call :offline
set RC=%ERRORLEVEL%
goto :result

:check
call :offline || (set RC=1& goto :result)
echo.
echo Camera: ON, USB Connection = Mass Storage, plugged in directly.
pause
call :camera check-only
goto :result

:status
call :offline || (set RC=1& goto :result)
echo.
echo Camera: ON, USB Connection = Mass Storage, plugged in directly.
pause
call :camera status
goto :result

:deploy
call :offline || (set RC=1& goto :result)
echo.
echo ============================================================
echo  About to DEPLOY to the camera. RAM only, nothing written to flash.
echo.
echo  Before you continue:
echo    1. Camera FW 2.00. The tool checks and stops if not.
echo    2. Camera freshly booted. If it was deployed before, or the last
echo       try failed half way: battery out 30 s, then power on.
echo    3. Bluetooth ON in the camera menu. The RAM disk needs it.
echo    4. USB Connection = Mass Storage, cable plugged in directly.
echo  Takes 30-90 s. Do NOT unplug or touch the camera while it runs.
echo ============================================================
pause
call :camera deploy
goto :result

:all
call :offline || (set RC=1& goto :result)
echo.
echo [offline] Checking the extra mods and custom sounds ...
"%PY%" -I -B -W ignore ..\..\tools\a7c_mod_test_deploy.py --all --dry-run || (set RC=1& goto :result)
echo.
echo ============================================================
echo  About to DEPLOY EVERYTHING to the camera. RAM only, nothing written to flash.
echo  Same checklist as Deploy (3):
echo    1. Camera FW 2.00, freshly booted (battery out 30 s if deployed before).
echo    2. Bluetooth ON in the camera menu.
echo    3. USB Connection = Mass Storage, cable plugged in directly.
echo  Custom sounds: up to 3 .wav or .bin files in the sounds folder,
echo  in name order = Custom 1, 2, 3 in Mods ^> Shutter Sound.
echo  Takes 30-90 s. Do NOT unplug or touch the camera while it runs.
echo ============================================================
pause
echo.
echo [camera] Running deploy + extras ...
powershell -NoProfile -Command "cmd /c '%PY% -u -I -B -W ignore ..\..\tools\a7c_mod_test_deploy.py --all --usb-backend libusb1 2>&1' | Tee-Object -Variable o; $rc=$LASTEXITCODE; $o | Out-File -FilePath '%LOG%' -Encoding utf8; exit $rc"
set RC=%ERRORLEVEL%
goto :result

:lut
call :offline || (set RC=1& goto :result)
echo.
echo  LUTs: every .cube file in the luts folder is packed and uploaded to the camera's RAM.
echo  Camera plugged in as usual - no card reader, no setting changes, SD card untouched.
echo  Do this after Deploy ^(3^). Deploy also uploads them automatically.
echo  On camera: MENU ^> Mods ^> Look Picker ^> Import tab ^> JERRY.BIN ^> OK.
echo.
pause
call :camera luts
goto :result

:camera
echo.
echo [camera] Running %1 ...
powershell -NoProfile -Command "cmd /c '%PY% -u -I -B -W ignore deploy_a7c_beta.py --mode %1 --usb-backend libusb1 2>&1' | Tee-Object -Variable o; $rc=$LASTEXITCODE; $o | Out-File -FilePath '%LOG%' -Encoding utf8; exit $rc"
set RC=%ERRORLEVEL%
exit /b %RC%

:result
echo.
echo ------------------------------------------------------------
if "%RC%"=="0" goto :ok
echo  FAILED, exit code %RC%.
if /i "%MODE%"=="verify" goto :tail
echo  Output saved to redeploy_last.log - send it to Claude.
if /i "%MODE%"=="deploy" echo  If it says INSTALL_RC=0 then "im.elf PID changed": unplug and look for the Mods tab first.
if /i "%MODE%"=="deploy" echo  Otherwise: unplug, battery out 30 s, power on, Bluetooth ON, replug, deploy again.
if /i "%MODE%"=="all" echo  If it says INSTALL_RC=0 then "im.elf PID changed": unplug and look for the Mods tab first.
if /i "%MODE%"=="all" echo  Otherwise: unplug, battery out 30 s, power on, Bluetooth ON, replug, try again.
goto :tail
:ok
echo  OK.
if /i "%MODE%"=="deploy" echo  Unplug USB, press MENU, open the Mods tab - far right.
if /i "%MODE%"=="all" echo  Unplug USB, press MENU, Mods tab: turn Shutter Sound ON first, then Screen Color.
:tail
echo ------------------------------------------------------------
pause
if defined ONESHOT exit /b %RC%
goto :menu
