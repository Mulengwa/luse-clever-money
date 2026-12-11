# LuSE Clever Money Dashboard — SQLite History Edition

This project keeps the LuSE historical record in SQLite and refreshes the Excel dashboard from the complete history on every run.

## What the project does

1. Reads the raw LuSE source workbook.
2. Calculates prices, returns, market capitalisation, weights, contributions, validation, breadth, gainers and decliners.
3. Saves the calculated history in `luse_history.sqlite3`.
4. Keeps previous dates and updates matching date/ticker records without creating duplicates.
5. Refreshes `Clever_Money_LuSE_Excel_Dashboard.xlsx` in place.
6. Keeps `PowerBI_Prices`, `Validation`, and `LASI Trend` historical, while `Contribution` and the visible dashboard show the latest date.\n7. Calculates two explicitly labelled LASI attribution scenarios: Scenario A retains the existing 2.7m Shoprite-share assumption; Scenario B uses 543m shares. Scenario A remains the legacy/default dashboard view.\n8. Stores a date-keyed daily dashboard snapshot in SQLite, including headline metrics and ranked gainers, decliners and contribution drivers.\n9. Records same-day FX availability in `FX_Diagnostics`; missing FX is not replaced with a hard-coded or carried-forward rate.

SQLite is the durable data store. Excel is the reporting/dashboard file. DB Browser for SQLite is optional and is only used to inspect the database.

## Files

- `luse_daily.py` — main import, calculation, SQLite persistence, and dashboard refresh script.
- `Clever_Money_LuSE_Excel_Dashboard.xlsx` — dashboard template.
- `schema.sql` — reference schema and helpful indexes for DB Browser.
- `requirements.txt` — Python packages required by the script.
- `run_luse_daily.bat` — Windows double-click/command-line helper.
- `run_luse_daily.sh` — Linux/macOS command-line helper.
- `.gitignore` — prevents the live database and temporary Excel files being committed accidentally.

## First-time setup on the laptop

1. Copy this project folder to the laptop.
2. Put the raw source workbook in the same folder, or use the `--source` argument. The raw workbook must contain the sheets expected by the original script: `DailyPrices1`, `All prices`, `IndexHistory1`, `CompanyMaster`, and optionally `FXRates` or `Sheet2`.
3. Install Python 3.10 or newer.
4. Open Command Prompt/PowerShell in the project folder and run:

```bash
python -m pip install -r requirements.txt
```

5. Run the script:

```bash
python luse_daily.py --source LuSE_Market_Dashboard_Template.xlsx --dashboard Clever_Money_LuSE_Excel_Dashboard.xlsx --db luse_history.sqlite3
```

If the source workbook has another name or location:

```bash
python luse_daily.py --source "C:\path\to\source.xlsx" --dashboard Clever_Money_LuSE_Excel_Dashboard.xlsx --db luse_history.sqlite3
```

The script prints the latest report date and the location of the refreshed database and dashboard.

## Daily workflow

1. Save or copy the latest source workbook into the project folder.
2. Close the dashboard workbook in Excel before running the script.
3. Run `run_luse_daily.bat` on Windows, or `./run_luse_daily.sh` on Linux/macOS.
4. Open `Clever_Money_LuSE_Excel_Dashboard.xlsx` and review the latest dashboard and the validation note.
5. Back up `luse_history.sqlite3` periodically.

Do not delete `luse_history.sqlite3`; it is the historical archive. If the same date is imported again, the latest calculation replaces that date/ticker record rather than adding a duplicate.

## Optional separate output copy

To create a separate copy while also refreshing the dashboard:

```bash
python luse_daily.py --source LuSE_Market_Dashboard_Template.xlsx --dashboard Clever_Money_LuSE_Excel_Dashboard.xlsx --db luse_history.sqlite3 --export LuSE_Daily_Output.xlsx
```

## Viewing the database in DB Browser for SQLite

Open `luse_history.sqlite3` in DB Browser for SQLite. Useful tables are:

- `PowerBI_Prices` — all retained price and contribution observations.
- `Validation` — all historical LASI/contribution validation rows.
- `LASI_Trend` — all historical index values and daily changes.
- `CompanyMaster` — the company reference data.\n- `Daily_Dashboard_Snapshot` — one saved dashboard snapshot per report date, including daily KPIs and ranked-list JSON.\n- `FX_Diagnostics` — same-day FX rates and missing-rate flags for USD-denominated observations.
- `_luse_metadata` — last-run metadata.

Useful checks:

```sql
SELECT MIN(Date), MAX(Date), COUNT(*) FROM PowerBI_Prices;
SELECT Date, COUNT(*) AS stocks FROM PowerBI_Prices GROUP BY Date ORDER BY Date DESC;
SELECT Date, Ticker, COUNT(*) AS duplicate_count
FROM PowerBI_Prices
GROUP BY Date, Ticker
HAVING duplicate_count > 1;
```

The final query should return no rows.\n\nTo review saved dashboard history:\n\n```sql\nSELECT Date, LASI, LASIChange, Advancers, Decliners, Unchanged,\n       ContributionResidual, ContributionResidual_ScenarioB, ResidualNote\nFROM Daily_Dashboard_Snapshot ORDER BY Date DESC;\n```

## GitHub recommendation

Store the Python script, README, schema, and helper files in GitHub. Keep the live database out of GitHub by default. The `.gitignore` file already excludes SQLite files, generated Excel outputs, and Python cache files.

Back up the database separately, for example to an external drive or private cloud storage. If you intentionally want a private GitHub backup, commit a dated copy such as `backups/luse_history_YYYY-MM-DD.sqlite3` only after checking that it contains no sensitive information.

## Important notes

- Always keep a backup of the database before changing the script or company master data. Each updated run now also creates a timestamped pre-update SQLite backup before writing.
- The script updates the dashboard workbook atomically through a temporary file, reducing the risk of leaving a partially written workbook after an interruption.
- If the source data is corrected for an earlier date, run the script again. The matching rows and that date's dashboard snapshot will be updated in SQLite and the dashboard will be rebuilt.\n- FX conversion is deliberately strict: USD observations without a same-day rate remain unconverted and are flagged in `FX_Diagnostics`. Do not publish REIZ-derived ZMW figures for dates with missing FX.\n- Scenario A is retained for continuity; Scenario B is a sensitivity case, not an official LuSE methodology claim. Neither scenario should be described as official constituent weighting without authoritative LuSE documentation.


## Mansa Market API (separate read-only source)

The optional `mansa_market_api.py` connector retrieves the LUSE market, stock-list and
indices endpoints independently of the existing LuSE workbook pipeline. It does not
write to the calculation inputs, dashboard, SQLite history or either LASI scenario.
See [docs/MANSA_API.md](docs/MANSA_API.md) for credential setup, observed response
fields, reconciliation rules and operating limits.

Set `MANSA_API_TOKEN` as an environment variable (or GitHub Actions secret); never
commit credentials. CI uses mocked API responses only. All reconciliation records
remain unapproved for calculation until discrepancies—including REIZ currency
conflicts—are reviewed against authoritative source evidence.
