@echo off
setlocal DisableDelayedExpansion
set "F0_MENTOR_FULL_PACK=%~dp0F0-Mentor-Academic-Full-Data"
set "F0_MENTOR_MODE=academic-full"
set "F0_MENTOR_ACADEMIC_ONLINE=0"
set "F0_MENTOR_DATA_ROOT="
set "F0_MENTOR_ENV_FILE="
set "F0_MENTOR_ENABLE_OPERATIONS=0"
set "AI_MENTOR_ENABLED=false"
set "PYTHONNOUSERSITE=1"
set "PYTHONUTF8=1"
set "PYTHONPATH="
if not exist "%~dp0F0-Mentor-Final\streamlit_academic_full.py" goto missing
if not exist "%~dp0F0-Mentor-Final\requirements.txt" goto missing
if not exist "%F0_MENTOR_FULL_PACK%\manifest.json" goto missing
if not exist "%F0_MENTOR_FULL_PACK%\academic_full.sqlite3" goto missing
pushd "%~dp0F0-Mentor-Final" || goto missing

set "F0PY=.venv\Scripts\python.exe"
call "%~dp0INSTALL_REQUIREMENTS.bat" --called
if errorlevel 1 (
    popd
    exit /b 1
)
echo Dang kiem tra manifest va SHA-256 cua Data Pack...
"%F0PY%" -B -c "from mvp.refined_store import load_snapshot; s=load_snapshot(); print(f'Snapshot verified: {len(s.symbols)} symbols')"
if errorlevel 1 goto invalid_pack
set "F0PORT="
for /f %%P in ('.venv\Scripts\python.exe -B -c "import socket; exec('for p in range(8502,8511):\n try:\n  with socket.socket() as probe: probe.bind((\'127.0.0.1\',p))\n except OSError: continue\n print(p); break')"') do set "F0PORT=%%P"
if not defined F0PORT goto no_port
set "F0URL=http://127.0.0.1:%F0PORT%"
echo Mo Dashboard tai %F0URL% . Nhan Ctrl+C de dung.
if not "%F0_ACADEMIC_SKIP_BROWSER%"=="1" start "" /b "%F0PY%" -B -c "import socket, time, webbrowser; from contextlib import closing; from urllib.request import build_opener, ProxyHandler; opener=build_opener(ProxyHandler({})); exec('for i in range(60):\n try:\n  with opener.open(' + repr('%F0URL%/_stcore/health') + ',timeout=1) as r:\n   if r.read().strip() == b\'ok\':\n    webbrowser.open(' + repr('%F0URL%') + '); break\n except OSError:\n  time.sleep(1)')"
"%F0PY%" -B -m streamlit run streamlit_academic_full.py --server.address=127.0.0.1 --server.port=%F0PORT% --server.headless=true --browser.gatherUsageStats=false
if errorlevel 1 goto server_failed
:success
popd
exit /b 0

:invalid_pack
echo LOI: Data Pack khong vuot kiem tra. Hay tai lai goi goc tu GitHub Release.
goto fail
:no_port
echo LOI: Khong co cong localhost trong khoang 8502-8510.
goto fail
:server_failed
echo LOI: Streamlit khong khoi dong duoc. Xem thong bao o tren.
:fail
popd
if not "%F0_ACADEMIC_NO_PAUSE%"=="1" pause
exit /b 1
:missing
echo LOI: Thieu source hoac Data Pack. Hay giai nen toan bo ZIP vao cung thu muc.
if not "%F0_ACADEMIC_NO_PAUSE%"=="1" pause
exit /b 1

