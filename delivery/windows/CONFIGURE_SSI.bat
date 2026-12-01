@echo off
setlocal DisableDelayedExpansion
if not defined LOCALAPPDATA goto failed
set "CONFIG=%LOCALAPPDATA%\F0-Mentor-Full-Connected\config"
set "ENV_FILE=%CONFIG%\.env"
set "TEMPLATE=%~dp0.env.example"
if not exist "%TEMPLATE%" set "TEMPLATE=%~dp0full-connected.env.example"
if not exist "%CONFIG%\" mkdir "%CONFIG%" || goto failed
if exist "%ENV_FILE%\" goto failed
if exist "%ENV_FILE%" goto existing
if exist "%ENV_FILE%.txt\" goto from_template
if not exist "%ENV_FILE%.txt" goto from_template
copy /-Y "%ENV_FILE%.txt" "%ENV_FILE%" <nul >nul
if not exist "%ENV_FILE%" goto failed
echo Da sao chep .env.txt sang .env. Ban .env.txt goc van con.
goto edit

:from_template
if not exist "%TEMPLATE%" goto failed
copy /-Y "%TEMPLATE%" "%ENV_FILE%" <nul >nul
if not exist "%ENV_FILE%" goto failed
goto edit

:existing
echo Dang mo .env hien co. Noi dung duoc giu nguyen.
if exist "%ENV_FILE%.txt" echo Chi doc .env. Ban .env.txt van con de doi chieu neu can.

:edit
echo Dien SSI ConsumerID va ConsumerSecret, sau do nhan Ctrl+S.
echo Dong va mo lai START_FULL.bat de nap cau hinh.
if /i "%~1"=="--prepare-only" exit /b 0
start "" "%SystemRoot%\System32\notepad.exe" "%ENV_FILE%"
if errorlevel 1 goto failed
exit /b 0

:failed
echo LOI: Khong mo duoc tep cau hinh. Kiem tra quyen ghi LocalAppData va giai nen day du ZIP.
if not "%F0_ACADEMIC_NO_PAUSE%"=="1" pause
exit /b 1
