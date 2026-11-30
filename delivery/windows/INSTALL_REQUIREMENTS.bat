@echo off
setlocal DisableDelayedExpansion
set "PYTHONUTF8=1"
set "PYTHONNOUSERSITE=1"
set "PYTHONPATH="
set "ROOT=%~dp0F0-Mentor-Final"
if not exist "%ROOT%\requirements.txt" goto failed_outside
if not exist "%ROOT%\scripts\install_requirements.py" goto failed_outside
pushd "%ROOT%" || goto failed_outside
set "VPY=.venv\Scripts\python.exe"
if exist "%VPY%" (
    "%VPY%" -I -X utf8 -B -c "import sys; raise SystemExit(sys.version_info[:2] != (3,12))" 2>nul
    if not errorlevel 1 goto ready
)
if exist ".venv" (
    if not exist ".venv\pyvenv.cfg" goto unsupported_venv
    for /f %%G in ('powershell.exe -NoProfile -Command "[guid]::NewGuid().ToString('N')"') do set "BACKUP=.venv-backup-%%G"
    call :backup
    if errorlevel 1 goto failed
)
if not "%F0_PYTHON312%"=="" (
    "%F0_PYTHON312%" -I -X utf8 -B -c "import sys; raise SystemExit(sys.version_info[:2] != (3,12))" 2>nul
    if not errorlevel 1 (
        "%F0_PYTHON312%" -I -X utf8 -m venv .venv
        if errorlevel 1 goto failed
        goto ready
    )
)
py -3.12 -I -X utf8 -B -c "import sys; raise SystemExit(sys.version_info[:2] != (3,12))" 2>nul
if not errorlevel 1 (
    py -3.12 -I -X utf8 -m venv .venv
    if errorlevel 1 goto failed
    goto ready
)
python -I -X utf8 -B -c "import sys; raise SystemExit(sys.version_info[:2] != (3,12))" 2>nul
if errorlevel 1 goto need_python
python -I -X utf8 -m venv .venv
if errorlevel 1 goto failed

:ready
"%VPY%" -I -X utf8 -B scripts\install_requirements.py
if errorlevel 1 goto failed
popd
if not "%~1"=="--called" if not "%F0_ACADEMIC_NO_PAUSE%"=="1" pause
exit /b 0

:backup
if not defined BACKUP exit /b 1
ren ".venv" "%BACKUP%"
if errorlevel 1 exit /b 1
echo Da giu lai moi truong cu tai %BACKUP%.
exit /b 0

:need_python
echo LOI: Hay cai Python 3.12, sau do chay lai INSTALL_REQUIREMENTS.bat.
goto failed
:unsupported_venv
echo LOI: Thu muc .venv khong co pyvenv.cfg. Hay chuyen no sang ten khac truoc khi cai lai.
:failed
popd
:failed_outside
echo LOI: Cai dat that bai. Kiem tra du thu muc giai nen, quyen ghi, dung luong va Internet.
if not "%F0_ACADEMIC_NO_PAUSE%"=="1" pause
exit /b 1

