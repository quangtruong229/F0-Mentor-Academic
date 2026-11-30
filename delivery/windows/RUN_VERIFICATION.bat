@echo off
setlocal DisableDelayedExpansion
set "F0_MENTOR_MODE=academic"
set "F0_MENTOR_DATA_ROOT="
set "F0_MENTOR_ENV_FILE="
set "F0_MENTOR_ACADEMIC_ONLINE=0"
set "PYTHONUTF8=1"
set "PYTHONPATH="
set "PYTHONNOUSERSITE=1"
set "F0_RESULTS=%~dp0Verification-Results"
set "F0_VERIFIER=%~dp0F0-Mentor-Synthetic-Verification\verify_synthetic.py"
if not exist "%F0_VERIFIER%" goto missing
call "%~dp0INSTALL_REQUIREMENTS.bat" --called
if errorlevel 1 exit /b 1
pushd "%~dp0F0-Mentor-Final" || goto missing
".venv\Scripts\python.exe" -B -c "import contextlib,csv,io,os,runpy,sys; from pathlib import Path; path=Path(os.environ['F0_RESULTS']); report=path/'CALCULATION_VALIDATION.csv'; report.unlink(missing_ok=True); sys.argv=[os.environ['F0_VERIFIER'],str(path)]; invalid=False; exec('try:\n with contextlib.redirect_stdout(io.StringIO()):\n  runpy.run_path(sys.argv[0],run_name=\'__main__\')\nexcept AssertionError:\n if not report.is_file(): raise\n invalid=True'); rows=list(csv.DictReader(report.read_text(encoding='utf-8-sig').splitlines())); passed=sum(r['result']=='PASS' for r in rows); failed=len(rows)-passed; print(f'PASS: {passed} | FAIL: {failed} | TOTAL: {len(rows)}'); print(report); raise SystemExit(invalid or not rows or failed>0)"
set "F0STATUS=%ERRORLEVEL%"
popd
if not "%F0_ACADEMIC_NO_PAUSE%"=="1" pause
exit /b %F0STATUS%
:missing
echo LOI: Thieu bo Synthetic Verification. Hay giai nen lai goi ban giao.
if not "%F0_ACADEMIC_NO_PAUSE%"=="1" pause
exit /b 1

