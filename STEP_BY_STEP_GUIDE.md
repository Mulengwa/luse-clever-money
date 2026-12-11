# LuSE Dashboard — Step-by-Step Guide

This guide is designed so that the technical work is done once and the daily routine stays simple.

## Part 1 — One-time setup

### Step 1: Transfer the ZIP to the laptop

Download or transfer:

`LuSE_Clever_Money_SQLite_Dashboard.zip`

Copy it from your phone to a folder on the laptop, for example:

```text
Documents\LuSE Dashboard\
```

### Step 2: Extract the ZIP

Right-click the ZIP file and choose **Extract All**.

After extraction, the folder should contain:

```text
README.md
STEP_BY_STEP_GUIDE.md
luse_daily.py
Clever_Money_LuSE_Excel_Dashboard.xlsx
requirements.txt
schema.sql
run_luse_daily.bat
run_luse_daily.sh
.gitignore
```

Do not rename the files unless you also change the command used to run the script.

### Step 3: Put the raw LuSE source workbook in the same folder

Copy your raw LuSE source workbook into this project folder.

The default filename expected by the Windows helper is:

```text
LuSE_Market_Dashboard_Template.xlsx
```

If your source workbook has a different name, either rename it to that name or use the manual command shown below.

The source workbook must contain the raw-data sheets used by the original process:

```text
DailyPrices1
All prices
IndexHistory1
CompanyMaster
```

It may also contain:

```text
FXRates
Sheet2
```

`Clever_Money_LuSE_Excel_Dashboard.xlsx` is the dashboard output/template. It is not the raw source workbook unless it contains the raw sheets listed above.

### Step 4: Install Python

If Python is not already installed:

1. Go to `https://www.python.org/downloads/`.
2. Download Python 3.10 or newer.
3. During installation, tick **Add Python to PATH**.
4. Finish the installation.

To check whether it is installed, open Command Prompt and run:

```text
python --version
```

### Step 5: Install the required Python packages

Open the project folder in File Explorer.

Click the address bar, type:

```text
cmd
```

and press Enter. A Command Prompt window will open in the project folder.

Run:

```text
python -m pip install -r requirements.txt
```

Wait for the installation to finish. This is normally needed only once.

### Step 6: Run the first import

In the same Command Prompt window, run:

```text
python luse_daily.py --source LuSE_Market_Dashboard_Template.xlsx --dashboard Clever_Money_LuSE_Excel_Dashboard.xlsx --db luse_history.sqlite3
```

The script will create:

```text
luse_history.sqlite3
```

This is your historical database. Do not delete it.

It will also update:

```text
Clever_Money_LuSE_Excel_Dashboard.xlsx
```

## Part 2 — Daily routine

After the one-time setup, your normal daily routine is only three steps.

### Step 1: Save the latest source data

Place the latest raw LuSE source workbook in the project folder.

If you use the same filename each day, replace the previous source workbook with the new one:

```text
LuSE_Market_Dashboard_Template.xlsx
```

Keep the dashboard workbook separate:

```text
Clever_Money_LuSE_Excel_Dashboard.xlsx
```

### Step 2: Run the update

Close the Excel dashboard if it is open.

Double-click:

```text
run_luse_daily.bat
```

Alternatively, open Command Prompt in the project folder and run:

```text
python luse_daily.py --source LuSE_Market_Dashboard_Template.xlsx --dashboard Clever_Money_LuSE_Excel_Dashboard.xlsx --db luse_history.sqlite3
```

Wait until the message below, or a similar success message, appears:

```text
Dashboard refreshed
```

### Step 3: Open the dashboard and analyse

Open:

```text
Clever_Money_LuSE_Excel_Dashboard.xlsx
```

Start with the **Daily Dashboard** sheet.

Then review the following in order:

1. LASI and LASI Change.
2. Advancers, decliners and unchanged stocks.
3. Estimated turnover.
4. Top gainers.
5. Top decliners.
6. Contribution drivers.
7. Residual Note.
8. LASI Trend.

The historical data remains in:

- `PowerBI_Prices`
- `Validation`
- `LASI Trend`

The `Contribution` sheet is intentionally focused on the latest report date.

## Part 3 — Financial analysis checklist

Before writing your financial insight, check:

### Market direction

- Did LASI rise or fall?
- Was the change large or small compared with recent sessions?
- Was the move supported by the tracked contribution universe?

### Market breadth

- Were there more advancers or decliners?
- Was the movement broad-based or driven by a few stocks?
- Were many stocks unchanged?

### Main drivers

- Which stocks contributed the most positive points?
- Which stocks contributed the most negative points?
- Are the biggest contributors also among the most actively traded stocks?

### Data confidence

- Read the `Residual Note` in the dashboard.
- If it says `Within tolerance`, the tracked universe broadly explains the LASI move.
- If it says `Moderate residual – use caution`, avoid overstating the attribution.
- If it says `Material residual – do not over-claim`, explicitly say that the tracked universe does not fully explain the index move.

### Analyst note

Use the Analyst Note box to write:

```text
What happened?
Why did it happen?
So what does it mean for the market or investors?
```

The script updates the factual portion of this note. Add your interpretation after `Why/So what:`.

## Part 4 — Checking history in DB Browser for SQLite

DB Browser is optional. You do not need it for the daily dashboard update.

Use it when you want to inspect history:

1. Open DB Browser for SQLite.
2. Choose **Open Database**.
3. Select `luse_history.sqlite3`.
4. Open the **Browse Data** tab.
5. Select `PowerBI_Prices`, `Validation`, or `LASI_Trend`.

The database should contain all dates processed so far.

Do not manually delete rows unless you have a backup.

## Part 5 — Backups

Once a week, close Excel and copy these two files to another location:

```text
luse_history.sqlite3
Clever_Money_LuSE_Excel_Dashboard.xlsx
```

A suitable backup location could be:

```text
Documents\LuSE Dashboard Backups\2026-12-04\
```

The most important file is:

```text
luse_history.sqlite3
```

It contains the historical data.

## Part 6 — GitHub

Use GitHub for:

- `luse_daily.py`
- `README.md`
- `STEP_BY_STEP_GUIDE.md`
- `schema.sql`
- `requirements.txt`
- the helper scripts

Do not normally commit:

- `luse_history.sqlite3`
- temporary source files
- generated output copies

The included `.gitignore` already excludes these files.

## If something goes wrong

### The script says a sheet is missing

The source workbook is probably not the raw source workbook, or a sheet has been renamed. Confirm that it contains:

```text
DailyPrices1
All prices
IndexHistory1
CompanyMaster
```

### Excel says the file is locked

Close `Clever_Money_LuSE_Excel_Dashboard.xlsx` and run the script again.

### The dashboard shows only the latest date

Check the `PowerBI_Prices` and `LASI Trend` sheets. Those are the historical sheets. The visible summary dashboard is intentionally for the latest date.

### You want to rerun the same source file

That is safe. Matching date/ticker records are updated rather than duplicated.

### You want to move to another laptop

Copy the entire project folder, especially:

```text
luse_history.sqlite3
```

Then install Python and the requirements on the new laptop. The database carries your history with it.
