"""Persist and reconcile Mansa snapshots without feeding LASI calculations.

Run after luse_daily.py:
  python mansa_dashboard_integration.py --db luse_history.sqlite3 \
      --dashboard Clever_Money_LuSE_Excel_Dashboard.xlsx

Mansa observations are always quarantined; this module never writes PowerBI_Prices.
"""
from __future__ import annotations

import argparse
import json
import os
import sqlite3
from datetime import datetime, timezone
from decimal import Decimal
from pathlib import Path
from typing import Any

from openpyxl import load_workbook

from mansa_market_api import MansaAPIError, MansaMarketClient, MansaQuote

SCHEMA = """
CREATE TABLE IF NOT EXISTS Mansa_Runs (
 run_id INTEGER PRIMARY KEY AUTOINCREMENT,
 retrieved_at_utc TEXT NOT NULL,
 status TEXT NOT NULL,
 endpoint_summary_json TEXT NOT NULL,
 error_message TEXT
);
CREATE TABLE IF NOT EXISTS Mansa_Observations (
 observation_id INTEGER PRIMARY KEY AUTOINCREMENT,
 ticker TEXT NOT NULL,
 market_date TEXT,
 retrieved_at_utc TEXT NOT NULL,
 price TEXT, change_value TEXT, change_pct TEXT, volume INTEGER,
 currency TEXT, exchange TEXT, market_cap TEXT,
 raw_json TEXT NOT NULL,
 run_id INTEGER NOT NULL REFERENCES Mansa_Runs(run_id),
 UNIQUE(ticker, market_date, retrieved_at_utc)
);
CREATE INDEX IF NOT EXISTS idx_mansa_obs_ticker_date
 ON Mansa_Observations(ticker, market_date);
CREATE TABLE IF NOT EXISTS Mansa_Reconciliation (
 reconciliation_id INTEGER PRIMARY KEY AUTOINCREMENT,
 run_id INTEGER NOT NULL REFERENCES Mansa_Runs(run_id),
 ticker TEXT NOT NULL,
 market_date TEXT,
 status TEXT NOT NULL,
 flags_json TEXT NOT NULL,
 mansa_price TEXT, luse_price TEXT,
 mansa_volume INTEGER, luse_volume INTEGER,
 mansa_currency TEXT, luse_currency TEXT,
 approved_for_calculation INTEGER NOT NULL DEFAULT 0,
 reviewed_by TEXT, reviewed_at_utc TEXT, approval_evidence TEXT,
 UNIQUE(run_id, ticker, market_date)
);
CREATE INDEX IF NOT EXISTS idx_mansa_recon_date_status
 ON Mansa_Reconciliation(market_date, status);
CREATE TABLE IF NOT EXISTS Mansa_FX (
 fx_id INTEGER PRIMARY KEY AUTOINCREMENT,
 base_currency TEXT,
 quote_currency TEXT,
 rate TEXT,
 market_date TEXT,
 retrieved_at_utc TEXT NOT NULL,
 raw_json TEXT NOT NULL,
 run_id INTEGER NOT NULL REFERENCES Mansa_Runs(run_id),
 UNIQUE(base_currency, quote_currency, market_date, retrieved_at_utc)
);
CREATE TABLE IF NOT EXISTS Mansa_Indices (
 index_code TEXT NOT NULL,
 market_date TEXT,
 retrieved_at_utc TEXT NOT NULL,
 value TEXT, change_value TEXT, change_pct TEXT,
 raw_json TEXT NOT NULL,
 run_id INTEGER NOT NULL REFERENCES Mansa_Runs(run_id),
 UNIQUE(index_code, market_date, retrieved_at_utc)
);
"""

def _str(value: Any) -> str | None:
    return None if value is None or value == "" else str(value)

def _decimal(value: Any) -> Decimal | None:
    try:
        return None if value in (None, "") else Decimal(str(value).replace(",", ""))
    except Exception:
        return None

def _date(value: Any) -> str | None:
    if not value:
        return None
    return str(value)[:10]

def _extract_indices(rows: list[dict[str, Any]]) -> list[dict[str, Any]]:
    return rows

def _local_rows(con: sqlite3.Connection) -> list[dict[str, Any]]:
    """Read the existing dashboard table using its real, possibly legacy schema.

    The production SQLite history uses PriceZMW (not Price) and may not have
    currency/volume columns. Missing optional fields remain NULL; a schema
    mismatch must never be disguised as an empty market dataset.
    """
    table = con.execute(
        "SELECT 1 FROM sqlite_master WHERE type='table' AND name='PowerBI_Prices'"
    ).fetchone()
    if not table:
        raise RuntimeError("PowerBI_Prices table is missing from the history database")
    columns = {row[1].lower(): row[1] for row in con.execute(
        "PRAGMA table_info(PowerBI_Prices)"
    )}
    def col(*names: str, required: bool = False) -> str:
        found = next((columns[n.lower()] for n in names if n.lower() in columns), None)
        if found:
            return '"' + found.replace('"', '""') + '"'
        if required:
            raise RuntimeError(
                "PowerBI_Prices is missing required column: " + "/".join(names)
            )
        return "NULL"
    sql = (
        "SELECT " + col("Date", required=True) + " AS date, "
        + col("Ticker", required=True) + " AS ticker, "
        + col("PriceZMW", "Price", "Close", required=True) + " AS price, "
        + col("Volume", "SharesTraded") + " AS volume, "
        + col("currency", "Currency", "PriceCurrency") + " AS currency "
        + "FROM PowerBI_Prices"
    )
    return [dict(r) for r in con.execute(sql).fetchall()]

def reconcile(mansa_rows: list[dict[str, Any]], local_rows: list[dict[str, Any]]) -> list[dict[str, Any]]:
    local = {}
    for row in local_rows:
        ticker = str(row.get("ticker") or "").strip().upper()
        day = _date(row.get("date"))
        if ticker and day:
            local[(ticker, day)] = row
    seen = set()
    output = []
    for raw in mansa_rows:
        q = MansaMarketClient.normalise_quote(raw)
        day = _date(q.as_of)
        key = (q.ticker, day)
        seen.add(key)
        counterpart = local.get(key)
        flags = []
        if not day:
            flags.append("MISSING_MARKET_DATE")
        if q.price is None:
            flags.append("MISSING_MANSA_PRICE")
        if q.volume is None:
            flags.append("MISSING_MANSA_VOLUME")
        if q.exchange and q.exchange != "LUSE":
            flags.append("EXCHANGE_MISMATCH")
        if counterpart is None:
            flags.append("MISSING_FROM_LUSE")
        else:
            lp = _decimal(counterpart.get("price"))
            if lp is None:
                flags.append("MISSING_LUSE_PRICE")
            elif q.price is not None and lp != q.price:
                flags.append("PRICE_MISMATCH")
            lv = counterpart.get("volume")
            if lv is None:
                flags.append("LUSE_VOLUME_UNKNOWN")
            elif q.volume is not None and int(lv) != q.volume:
                flags.append("VOLUME_MISMATCH")
            lc = _str(counterpart.get("currency"))
            if lc and q.currency and lc.upper() != q.currency.upper():
                flags.append("CURRENCY_MISMATCH")
        if q.ticker == "REIZ":
            flags.append("REIZ_CURRENCY_REQUIRES_AUTHORITATIVE_REVIEW")
        # A mandatory currency/denomination review is a hard stop even when
        # other fields are incomplete; do not hide the REIZ control behind a
        # generic data-quality status.
        if "REIZ_CURRENCY_REQUIRES_AUTHORITATIVE_REVIEW" in flags:
            status = "REQUIRES_MANUAL_REVIEW"
        elif not flags:
            status = "MATCHED"
        elif any(x.startswith("MISSING_") or "UNKNOWN" in x for x in flags):
            status = "INCOMPLETE_DATA"
        else:
            status = "REQUIRES_MANUAL_REVIEW"
        output.append({
            "ticker": q.ticker, "market_date": day, "status": status, "flags": flags,
            "mansa_price": _str(q.price), "luse_price": _str(counterpart.get("price")) if counterpart else None,
            "mansa_volume": q.volume, "luse_volume": counterpart.get("volume") if counterpart else None,
            "mansa_currency": q.currency, "luse_currency": counterpart.get("currency") if counterpart else None,
        })
    for (ticker, day), row in local.items():
        if (ticker, day) not in seen:
            output.append({
                "ticker": ticker, "market_date": day, "status": "MISSING_FROM_MANSA",
                "flags": ["MISSING_FROM_MANSA"], "mansa_price": None,
                "luse_price": _str(row.get("price")), "mansa_volume": None,
                "luse_volume": row.get("volume"), "mansa_currency": None,
                "luse_currency": row.get("currency"),
            })
    return output

def persist(db: Path, stocks: list[dict[str, Any]], indices: list[dict[str, Any]],
            markets: list[dict[str, Any]], forex: list[dict[str, Any]], errors: list[str]) -> tuple[int, list[dict[str, Any]]]:
    db.parent.mkdir(parents=True, exist_ok=True)
    retrieved = datetime.now(timezone.utc).isoformat()
    with sqlite3.connect(db) as con:
        con.row_factory = sqlite3.Row
        con.execute("PRAGMA foreign_keys=ON")
        con.executescript(SCHEMA)
        local = _local_rows(con)
        results = reconcile(stocks, local)
        status = "SUCCESS" if not errors else ("PARTIAL" if stocks or indices or markets else "FAILED")
        cur = con.execute(
            "INSERT INTO Mansa_Runs(retrieved_at_utc,status,endpoint_summary_json,error_message) VALUES(?,?,?,?)",
            (retrieved, status, json.dumps({"stocks":len(stocks),"indices":len(indices),"markets":len(markets),"forex":len(forex)}), "; ".join(errors) or None)
        )
        run_id = int(cur.lastrowid)
        for raw in stocks:
            q = MansaMarketClient.normalise_quote(raw)
            con.execute("""INSERT OR IGNORE INTO Mansa_Observations
             (ticker,market_date,retrieved_at_utc,price,change_value,change_pct,volume,currency,exchange,market_cap,raw_json,run_id)
             VALUES(?,?,?,?,?,?,?,?,?,?,?,?)""",
             (q.ticker,_date(q.as_of),retrieved,_str(q.price),_str(q.change),_str(q.change_pct),q.volume,q.currency,q.exchange,
              _str(raw.get("market_cap") or raw.get("marketcap")),json.dumps(raw,sort_keys=True,default=str),run_id))
        for raw in forex:
            base = str(raw.get("base") or raw.get("base_currency") or raw.get("from") or "")
            quote = str(raw.get("quote") or raw.get("quote_currency") or raw.get("to") or "")
            rate = raw.get("rate") or raw.get("mid") or raw.get("close")
            con.execute("""INSERT OR IGNORE INTO Mansa_FX
             (base_currency,quote_currency,rate,market_date,retrieved_at_utc,raw_json,run_id)
             VALUES(?,?,?,?,?,?,?)""",
             (base.upper() or None,quote.upper() or None,_str(rate),
              _date(raw.get("date") or raw.get("as_of")),retrieved,
              json.dumps(raw,sort_keys=True,default=str),run_id))
        for raw in indices:
            code = str(raw.get("code") or raw.get("ticker") or raw.get("symbol") or raw.get("name") or "UNKNOWN")
            con.execute("""INSERT OR IGNORE INTO Mansa_Indices
             (index_code,market_date,retrieved_at_utc,value,change_value,change_pct,raw_json,run_id)
             VALUES(?,?,?,?,?,?,?,?)""",
             (code,_date(raw.get("as_of") or raw.get("updated_at") or raw.get("date")),retrieved,
              _str(raw.get("value") or raw.get("index_value")), _str(raw.get("change")),
              _str(raw.get("change_pct")),json.dumps(raw,sort_keys=True,default=str),run_id))
        for item in results:
            con.execute("""INSERT OR REPLACE INTO Mansa_Reconciliation
             (run_id,ticker,market_date,status,flags_json,mansa_price,luse_price,mansa_volume,luse_volume,
              mansa_currency,luse_currency,approved_for_calculation)
             VALUES(?,?,?,?,?,?,?,?,?,?,?,0)""",
             (run_id,item["ticker"],item["market_date"],item["status"],json.dumps(item["flags"]),
              item["mansa_price"],item["luse_price"],item["mansa_volume"],item["luse_volume"],
              item["mansa_currency"],item["luse_currency"]))
    return run_id, results

def update_workbook(path: Path, results: list[dict[str, Any]], retrieved_at: str) -> None:
    if not path.exists():
        raise FileNotFoundError(f"Dashboard workbook not found: {path}")
    wb = load_workbook(path)
    name = "Mansa Reconciliation"
    ws = wb[name] if name in wb.sheetnames else wb.create_sheet(name)
    ws.delete_rows(1, ws.max_row)
    ws.append(["Mansa vs LuSE — quarantined reconciliation", retrieved_at])
    ws.append(["Not an input to LASI calculations. No Mansa observations are approved automatically."])
    headers = ["Ticker","Market date","Status","Flags","Mansa price","LuSE price","Mansa volume","LuSE volume","Mansa currency","LuSE currency","Approved"]
    ws.append(headers)
    for r in results:
        ws.append([r.get("ticker"),r.get("market_date"),r.get("status"),", ".join(r.get("flags",[])),
                   r.get("mansa_price"),r.get("luse_price"),r.get("mansa_volume"),r.get("luse_volume"),
                   r.get("mansa_currency"),r.get("luse_currency"),"NO"])
    ws.freeze_panes = "A4"
    ws.auto_filter.ref = f"A3:K{max(3,ws.max_row)}"
    wb.save(path)
    wb.close()

def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--db", type=Path, default=Path("luse_history.sqlite3"))
    parser.add_argument("--dashboard", type=Path, default=Path("Clever_Money_LuSE_Excel_Dashboard.xlsx"))
    parser.add_argument("--base-url", default=os.getenv("MANSA_API_BASE_URL", "https://mansaapi.com/api/v1"))
    parser.add_argument("--market-date", help="Retrieve historical daily stock observations for YYYY-MM-DD (Mansa Pro history endpoint)")
    args = parser.parse_args()
    client = MansaMarketClient(base_url=args.base_url)
    stocks, indices, markets, forex, errors = [], [], [], [], []
    if args.market_date:
        try:
            datetime.strptime(args.market_date, "%Y-%m-%d")
        except ValueError:
            parser.error("--market-date must use YYYY-MM-DD")
        try:
            listed = client.stocks()
        except MansaAPIError as exc:
            listed = []
            errors.append(f"stock list: {exc}")
        if not listed:
            errors.append("historical stocks: no LuSE ticker list was returned")
        for item in listed:
            ticker = str(item.get("ticker") or item.get("symbol") or item.get("code") or "").strip().upper()
            if not ticker:
                continue
            try:
                points = client.stock_history(ticker, args.market_date, args.market_date)
                stocks.extend(points)
            except MansaAPIError as exc:
                errors.append(f"{ticker} history: {exc}")
        # Do not mix today's live snapshots into a dated historical retrieval.
    else:
        for label, fn, target in (("markets",client.markets,markets),("stocks",client.stocks,stocks),("indices",client.indices,indices),("forex",client.forex,forex)):
            try:
                target.extend(fn())
            except MansaAPIError as exc:
                errors.append(f"{label}: {exc}")
    if not stocks and not indices and not markets and not forex:
        # Persist the failed attempt for auditability without touching the workbook.
        db.parent.mkdir(parents=True, exist_ok=True)
        with sqlite3.connect(args.db) as con:
            con.executescript(SCHEMA)
            con.execute(
                "INSERT INTO Mansa_Runs(retrieved_at_utc,status,endpoint_summary_json,error_message) VALUES(?,?,?,?,?)".replace("VALUES(?,?,?,?,?)","VALUES(?,?,?,?)"),
                (datetime.now(timezone.utc).isoformat(), "FAILED",
                 json.dumps({"market_date": args.market_date, "stocks": 0, "indices": 0, "markets": 0, "forex": 0}),
                 "; ".join(errors) or "No records returned")
            )
        print("FAILED: no Mansa records retrieved; " + "; ".join(errors))
        return 2
    run_id, results = persist(args.db, stocks, indices, markets, forex, errors)
    update_workbook(args.dashboard, results, datetime.now(timezone.utc).isoformat())
    counts = {}
    for r in results: counts[r["status"]] = counts.get(r["status"],0)+1
    print(json.dumps({"run_id":run_id,"requested_market_date":args.market_date,"retrieved_market_dates":sorted({str(x.get("date") or x.get("as_of") or "")[:10] for x in stocks}),"retrieved_stocks":len(stocks),"retrieved_indices":len(indices),
                      "retrieved_markets":len(markets),"retrieved_forex":len(forex),"reconciliation":counts,
                      "api_errors":errors,"approved_for_calculation":0},indent=2))
    return 1 if errors else 0

if __name__ == "__main__":
    raise SystemExit(main())
