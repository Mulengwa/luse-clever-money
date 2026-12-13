@echo off
setlocal EnableExtensions
cd /d "%~dp0"
title LuSE Clever Money - Daily and Mansa Refresh

echo ============================================================
echo LuSE Clever Money - Dashboard Refresh
echo ============================================================
echo.

if not exist "luse_daily.py" (
  echo ERROR: luse_daily.py was not found. Extract the complete project ZIP.
  goto :failed
)
if not exist "mansa_dashboard_integration.py" (
  echo ERROR: Mansa integration module is missing.
  goto :failed
)
if not exist "LuSE_Market_Dashboard_Template.xlsx" (
  echo ERROR: Raw LuSE source workbook is missing.
  echo Expected: LuSE_Market_Dashboard_Template.xlsx
  goto :failed
)
if not exist "Clever_Money_LuSE_Excel_Dashboard.xlsx" (
  echo ERROR: Dashboard workbook is missing.
  goto :failed
)

where py >nul 2>nul
if %errorlevel%==0 (
  set "PYTHON=py -3"
) else (
  where python >nul 2>nul
  if errorlevel 1 (
    echo ERROR: Python 3 was not found. Install Python 3.10+ and enable PATH.
    goto :failed
  )
  set "PYTHON=python"
)

if "%MANSA_API_TOKEN%"=="" (
  echo WARNING: MANSA_API_TOKEN is not configured in Windows.
  echo LuSE refresh can run, but Mansa retrieval will fail until the token is configured.
  echo Do not paste your token into this window or share it in chat.
  echo.
)

echo Checking Python dependencies...
%PYTHON% -m pip install -r requirements.txt
if errorlevel 1 goto :failed

echo.
echo [1/2] Refreshing LuSE calculations, dashboard and SQLite history...
if exist "Clever_Money_LuSE_Excel_Dashboard.xlsx" (
  echo Close the dashboard in Excel before continuing.
)
%PYTHON% luse_daily.py --source "LuSE_Market_Dashboard_Template.xlsx" --dashboard "Clever_Money_LuSE_Excel_Dashboard.xlsx" --db "luse_history.sqlite3"
if errorlevel 1 goto :failed

echo.
echo [2/2] Mansa Market retrieval and reconciliation.
:choose_mansa_mode
echo Choose the Mansa data retrieval mode:
echo   1. Historical market date (enter any date in YYYY-MM-DD format)
echo   2. Latest available snapshot
echo.
set "MANSA_MODE="
set /p MANSA_MODE=Enter 1 or 2: 
if "%MANSA_MODE%"=="1" goto :historical_date
if "%MANSA_MODE%"=="2" goto :latest_snapshot
echo Invalid choice. Please enter 1 or 2.
echo.
goto :choose_mansa_mode

:historical_date
set "MANSA_DATE="
set /p MANSA_DATE=Enter historical market date (YYYY-MM-DD): 
if "%MANSA_DATE%"=="" (
  echo A date is required for historical retrieval.
  goto :historical_date
)
%PYTHON% -c "import os; from datetime import date,datetime; s=os.environ['MANSA_DATE']; d=datetime.strptime(s,'%%Y-%%m-%%d').date(); raise SystemExit(0 if d.isoformat()==s and d<=date.today() else 1)" >nul 2>nul
if errorlevel 1 (
  echo Invalid date, or date is in the future. Use a real historical date in YYYY-MM-DD format.
  goto :historical_date
)
%PYTHON% mansa_dashboard_integration.py --db "luse_history.sqlite3" --dashboard "Clever_Money_LuSE_Excel_Dashboard.xlsx" --market-date "%MANSA_DATE%"
goto :mansa_result

:latest_snapshot
%PYTHON% mansa_dashboard_integration.py --db "luse_history.sqlite3" --dashboard "Clever_Money_LuSE_Excel_Dashboard.xlsx"

:mansa_result
if errorlevel 1 (
  echo.
  echo WARNING: LuSE refresh completed, but Mansa retrieval did NOT complete successfully.
  echo Check the Mansa error above and the Mansa_Runs table in SQLite.
  echo The workbook may show the previous Mansa reconciliation snapshot.
  goto :partial
)

echo.
echo SUCCESS: LuSE refresh and Mansa retrieval/reconciliation completed.
echo Open Clever_Money_LuSE_Excel_Dashboard.xlsx and inspect the Mansa Reconciliation sheet.
echo Mansa observations remain quarantined and are not fed into LASI.
echo Keep luse_history.sqlite3 - it contains the historical record.
echo.
pause
exit /b 0

:partial
echo LuSE refreshed; Mansa is NOT confirmed current. Do not treat old Mansa rows as new data.
echo.
pause
exit /b 2

:failed
echo.
echo FAILED: dashboard refresh was not confirmed. Read the error above.
echo.
pause
exit /b 1
