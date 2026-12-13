# LuSE Clever Money Dashboard — SQLite History Edition

This project keeps the LuSE historical record in SQLite and refreshes the Excel dashboard from the complete history on every run.

## What the project does

1. Reads the raw LuSE source workbook.
2. Calculates prices, returns, market capitalisation, weights, contributions, validation, breadth, gainers and decliners.
3. Saves the calculated history in `luse_history.sqlite3`.
4. Keeps previous dates and updates matching date/ticker records without creating duplicates.
5. Refreshes `Clever_Money_LuSE_Excel_Dashboard.xlsx` in place.
6. Keeps `PowerBI_Prices`, `Validation`, and `LASI Trend` historical, while `Contribution` and the visible dashboard show the latest date.
7. Calculates two explicitly labelled LASI attribution scenarios: Scenario A retains the existing 2.7m Shoprite-share assumption; Scenario B uses 543m shares. Scenario A remains the legacy/default dashboard view.
8. Stores a date-keyed daily dashboard snapshot in SQLite, including headline metrics and ranked gainers, decliners and contribution drivers.
9. Records same-day FX availability in `FX_Diagnostics`; missing FX is not replaced with a hard-coded or carried-forward rate.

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

## Mansa retrieval and reconciliation

The Windows launcher runs the LuSE refresh first and then the separate Mansa integration. Set the Windows environment variable `MANSA_API_TOKEN` before running it; do not store the key in source files.

When prompted for a market date, enter a date such as `2026-12-11` to request that exact historical session. Leave it blank only when you want the latest Mansa snapshot. Historical requests use Mansa's per-stock `/markets/exchanges/LUSE/stocks/{ticker}/history` endpoint with identical `from` and `to` dates. Mansa documents this history endpoint as Pro-tier; an account without access, or an API rate limit, will be reported as a failed/partial retrieval. A later live snapshot is never relabelled as a historical date.

The Mansa reconciliation sheet is refreshed only after at least one Mansa dataset is retrieved and persisted. If retrieval fails, the prior sheet is left intact and the command exits non-zero; check the run record in `Mansa_Runs`. Retrieved Mansa records remain quarantined, with `approved_for_calculation=0`; they are not written to `PowerBI_Prices` and do not alter either LASI scenario.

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
- `CompanyMaster` — the company reference data.
- `Daily_Dashboard_Snapshot` — one saved dashboard snapshot per report date, including daily KPIs and ranked-list JSON.
- `FX_Diagnostics` — same-day FX rates and missing-rate flags for USD-denominated observations.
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

The final query should return no rows.

To review saved dashboard history:

```sql
SELECT Date, LASI, LASIChange, Advancers, Decliners, Unchanged,
       ContributionResidual, ContributionResidual_ScenarioB, ResidualNote
FROM Daily_Dashboard_Snapshot ORDER BY Date DESC;
```

## GitHub recommendation

Store the Python script, README, schema, and helper files in GitHub. Keep the live database out of GitHub by default. The `.gitignore` file already excludes SQLite files, generated Excel outputs, and Python cache files.

Back up the database separately, for example to an external drive or private cloud storage. If you intentionally want a private GitHub backup, commit a dated copy such as `backups/luse_history_YYYY-MM-DD.sqlite3` only after checking that it contains no sensitive information.

## Important notes

- Always keep a backup of the database before changing the script or company master data. Each updated run now also creates a timestamped pre-update SQLite backup before writing.
- The script updates the dashboard workbook atomically through a temporary file, reducing the risk of leaving a partially written workbook after an interruption.
- If the source data is corrected for an earlier date, run the script again. The matching rows and that date's dashboard snapshot will be updated in SQLite and the dashboard will be rebuilt.
- FX conversion is deliberately strict: USD observations without a same-day rate remain unconverted and are flagged in `FX_Diagnostics`. Do not publish REIZ-derived ZMW figures for dates with missing FX.
- Scenario A is retained for continuity; Scenario B is a sensitivity case, not an official LuSE methodology claim. Neither scenario should be described as official constituent weighting without authoritative LuSE documentation.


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


## Mansa Market snapshot and reconciliation

After running the normal LuSE pipeline, run the optional Mansa integration:

```bash
export MANSA_API_TOKEN="..."
python mansa_dashboard_integration.py --db luse_history.sqlite3 --dashboard Clever_Money_LuSE_Excel_Dashboard.xlsx
```

The connector uses the documented Mansa API host `https://mansaapi.com/api/v1`, Bearer authentication and paginated LuSE stock-list retrieval. The Mansa integration stores raw quote observations, index observations, run metadata and per-ticker reconciliation in `Mansa_Observations`, `Mansa_Indices`, `Mansa_Runs` and `Mansa_Reconciliation`.

Mansa data is **quarantined**: the integration never writes Mansa prices into `PowerBI_Prices`, never changes either LASI scenario, and never approves observations automatically. It adds a `Mansa Reconciliation` worksheet to the existing dashboard workbook. REIZ is always marked for authoritative currency review; no conversion is performed by this integration. A missing local volume remains unknown rather than being treated as a zero.

Run the Mansa step after a successful `luse_daily.py` refresh so the local source observations are current. If the API is unavailable, the script exits non-zero and does not represent the run as successful. Historical quote endpoints are not currently called by this snapshot integration; historical API access and subscription entitlement must be checked separately. A snapshot records what was available at retrieval time and does not backfill prior trading days.
