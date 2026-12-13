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
echo Enter a historical market date such as 2026-12-11 to request that exact date.
echo Leave blank to retrieve the latest available Mansa snapshot instead.
set "MANSA_DATE="
set /p MANSA_DATE=Historical market date (YYYY-MM-DD), or Enter for latest: 

if not "%MANSA_DATE%"=="" (
  %PYTHON% mansa_dashboard_integration.py --db "luse_history.sqlite3" --dashboard "Clever_Money_LuSE_Excel_Dashboard.xlsx" --market-date "%MANSA_DATE%"
) else (
  %PYTHON% mansa_dashboard_integration.py --db "luse_history.sqlite3" --dashboard "Clever_Money_LuSE_Excel_Dashboard.xlsx"
)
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
