@echo off
setlocal
title Smart Canteen Food Waste Planner
cd /d "%~dp0"

where python >nul 2>nul
if errorlevel 1 (
    echo [error] Python was not found on PATH. Install Python 3.11+ from python.org and try again.
    pause
    exit /b 1
)

:menu
echo.
echo  ==============================================
echo   Smart Canteen Food Waste Planner  (ML-05)
echo  ==============================================
echo   1. Open dashboard on this computer   (default)
echo   2. Open dashboard + share a PUBLIC link (anyone on the internet)
echo   3. Install / update requirements
echo   4. Regenerate synthetic data + retrain
echo   5. Run tests (saves evidence\test_log.txt)
echo   6. Rebuild PDFs (SRS + final report)
echo   7. Full setup: install, data, train, tests, evidence, dashboard
echo   0. Exit
echo.
set "choice=1"
set /p "choice=Choose [1]: "

if "%choice%"=="1" goto dashboard
if "%choice%"=="2" goto public
if "%choice%"=="3" goto install
if "%choice%"=="4" goto retrain
if "%choice%"=="5" goto tests
if "%choice%"=="6" goto pdfs
if "%choice%"=="7" goto full
if "%choice%"=="0" exit /b 0
echo Invalid choice.
goto menu

:install
python -m pip install -r requirements.txt
if errorlevel 1 (echo [error] Package install failed. & pause & goto menu)
goto menu

:retrain
python cli.py generate || (echo [error] Data generation failed. & pause & goto menu)
python cli.py train    || (echo [error] Training failed. & pause & goto menu)
python tools\acceptance_evidence.py
goto menu

:tests
if not exist evidence mkdir evidence
python -m pytest -v -p no:cacheprovider --junitxml=evidence\junit_results.xml > evidence\test_log.txt 2>&1
python tools\strip_junit_host.py
type evidence\test_log.txt | findstr /r /c:"passed" /c:"failed" /c:"error"
echo Full log: evidence\test_log.txt
pause
goto menu

:pdfs
python tools\md2pdf.py docs\SRS.md SRS.pdf "ML-05 | Smart Canteen Food Waste Planner | Software Requirements Specification"
python tools\md2pdf.py docs\final_report.md final_report.pdf "ML-05 | Smart Canteen Food Waste Planner | Final report"
python tools\md2pdf.py docs\use_case.md docs\use_case.pdf "ML-05 | T1 use case and traceability"
goto menu

:full
python -m pip install -r requirements.txt || (echo [error] Package install failed. & pause & goto menu)
python cli.py generate || (echo [error] Data generation failed. & pause & goto menu)
python cli.py train    || (echo [error] Training failed. & pause & goto menu)
if not exist evidence mkdir evidence
python -m pytest -v -p no:cacheprovider --junitxml=evidence\junit_results.xml > evidence\test_log.txt 2>&1
python tools\strip_junit_host.py
type evidence\test_log.txt | findstr /r /c:"passed" /c:"failed"
python tools\acceptance_evidence.py
goto dashboard

:prepare
python -c "import streamlit, plotly, sklearn, scipy" >nul 2>nul
if errorlevel 1 (
    echo Installing missing packages...
    python -m pip install -r requirements.txt
)
if not exist data\raw\canteen_daily_log_raw.csv python cli.py generate
if not exist models\demand_model_latest.joblib python cli.py train
exit /b 0

:dashboard
call :prepare
python tools\launch.py
pause
goto menu

:public
call :prepare
call :need_cloudflared
python tools\launch.py --public
pause
goto menu

:need_cloudflared
python -c "import sys; sys.path.insert(0, 'tools'); import launch; sys.exit(0 if launch.find_cloudflared() else 1)"
if not errorlevel 1 exit /b 0
echo.
echo  A public link needs the free tool "cloudflared" from Cloudflare (one-time install, about 20 MB).
set "inst=N"
set /p "inst=Install it now with winget? [Y/N]: "
if /i not "%inst%"=="Y" exit /b 0
winget install --id Cloudflare.cloudflared --accept-source-agreements --accept-package-agreements
exit /b 0
