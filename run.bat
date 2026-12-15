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
echo   1. Open dashboard            (default)
echo   2. Install / update requirements
echo   3. Regenerate synthetic data + retrain
echo   4. Run tests (saves evidence\test_log.txt)
echo   5. Rebuild PDFs (SRS + final report)
echo   6. Full setup: install, data, train, tests, evidence, dashboard
echo   0. Exit
echo.
set "choice=1"
set /p "choice=Choose [1]: "

if "%choice%"=="1" goto dashboard
if "%choice%"=="2" goto install
if "%choice%"=="3" goto retrain
if "%choice%"=="4" goto tests
if "%choice%"=="5" goto pdfs
if "%choice%"=="6" goto full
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

:dashboard
python -c "import streamlit, plotly, sklearn, scipy" >nul 2>nul
if errorlevel 1 (
    echo Installing missing packages...
    python -m pip install -r requirements.txt || (echo [error] Package install failed. & pause & goto menu)
)
if not exist data\raw\canteen_daily_log_raw.csv python cli.py generate
if not exist models\demand_model_latest.joblib python cli.py train
echo.
echo Starting dashboard at http://localhost:8501  (press Ctrl+C here to stop)
python -m streamlit run app.py --server.port 8501 --server.headless false
pause
goto menu
