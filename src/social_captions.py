import os, sqlite3
from pathlib import Path

DB = "luse_v2.db"
POST_DIR = Path("posts")
REPORT_DATE = os.environ.get("REPORT_DATE", "").strip()
if not REPORT_DATE:
    raise SystemExit("REPORT_DATE is required")

with sqlite3.connect(DB) as conn:
    row = conn.execute(
        "SELECT ticker, change FROM daily_prices WHERE date=? ORDER BY change DESC LIMIT 1",
        (REPORT_DATE,),
    ).fetchone()
    market = conn.execute(
        "SELECT index_name,index_value,index_change,index_change_pct,market_cap "
        "FROM daily_market_snapshot WHERE date=?", (REPORT_DATE,)
    ).fetchone()

if not row or not market:
    raise SystemExit(f"No validated daily snapshot for {REPORT_DATE}; refusing to write a fallback caption")

ticker, change_pct = row
name, index_value, index_change, index_pct, market_cap = market
direction = "gained" if change_pct > 0 else "declined" if change_pct < 0 else "was unchanged"
caption = (
    f"LuSE Daily Wrap — {REPORT_DATE}\n\n"
    f"{name}: {index_value:,.2f} ({index_change:+,.2f} points; {index_pct:+,.4f}%).\n"
    f"Market capitalisation reported by source: {market_cap}.\n"
    f"Top percentage gainer in the retrieved snapshot: {ticker} ({change_pct:+.2f}%).\n\n"
    "Source: Mansa API. Figures are source-reported snapshot data, not an independent "
    "reconciliation with the official LuSE daily report.\n\n"
    "#LuSE #Zambia #Investing"
)
POST_DIR.mkdir(parents=True, exist_ok=True)
files = sorted(POST_DIR.glob(f"Daily_Wrap_{REPORT_DATE}.png"))
if not files:
    raise SystemExit(f"Daily graphic for {REPORT_DATE} is missing")
txt = files[0].with_name(files[0].stem + "_caption.txt")
txt.write_text(caption, encoding="utf-8")
print(f"Saved evidence-qualified caption: {txt}")
