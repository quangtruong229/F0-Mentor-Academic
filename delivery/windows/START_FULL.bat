@echo off
setlocal DisableDelayedExpansion
if not exist "%LOCALAPPDATA%\F0-Mentor-Full-Connected\config\.env" (
    echo Chua co tep .env. Chay CONFIGURE_SSI.bat de khai bao SSI DATA.
    echo Van co the mo Dashboard va xem du lieu lich su.
)
call "%~dp0INSTALL_REQUIREMENTS.bat" --called
if errorlevel 1 exit /b 1
pushd "%~dp0F0-Mentor-Final" || exit /b 1
".venv\Scripts\python.exe" -I -X utf8 -B -c "import sys; sys.path.insert(0, '.'); from scripts.full_connected import main; raise SystemExit(main())" app %*
set "F0_RESULT=%ERRORLEVEL%"
popd
if not "%F0_RESULT%"=="0" if not "%F0_ACADEMIC_NO_PAUSE%"=="1" pause
exit /b %F0_RESULT%
