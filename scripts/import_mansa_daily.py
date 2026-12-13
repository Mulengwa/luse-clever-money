"""Import a validated Mansa daily snapshot into the legacy daily-wrap database.

This is deliberately separate from luse_daily.py and luse_history.sqlite3:
it stores only observed daily quotes and headline index data. It does not
calculate LASI attribution or alter the Excel dashboard.
"""
import json
import os
import sqlite3
from datetime import datetime
from pathlib import Path

REPORT_DATE = os.environ.get("REPORT_DATE", "").strip()
INPUT = Path(os.environ.get("MANSA_SNAPSHOT_DIR", "mansa_" + REPORT_DATE))
DB = Path(os.environ.get("DAILY_WRAP_DB", "luse_v2.db"))


def load(name):
    path = INPUT / (name + ".json")
    if not path.exists():
        raise FileNotFoundError(f"Required Mansa response missing: {path}")
    return json.loads(path.read_text(encoding="utf-8"))


def body(payload, label):
    if payload.get("_http_status") != 200 or not isinstance(payload.get("_body"), dict):
        raise ValueError(f"{label} endpoint did not return HTTP 200 JSON")
    data = payload["_body"].get("data")
    if not data:
        raise ValueError(f"{label} endpoint returned no data")
    return data


def main():
    if not REPORT_DATE:
        raise ValueError("REPORT_DATE is required; refusing to infer a report date")
    datetime.strptime(REPORT_DATE, "%Y-%m-%d")

    stocks = body(load("stocks"), "stocks")
    indices = body(load("indices"), "indices")
    market = body(load("markets"), "market")
    if not isinstance(stocks, list) or len(stocks) < 20:
        raise ValueError(f"Unexpected stock coverage: {len(stocks) if isinstance(stocks, list) else 'not a list'}")
    if not isinstance(indices, list) or not isinstance(market, dict):
        raise ValueError("Unexpected index or market response shape")

    quotes = []
    for row in stocks:
        ticker = str(row.get("ticker") or "").strip().upper()
        as_of = str(row.get("as_of") or "")[:10]
        currency = str(row.get("currency") or "").upper()
        if not ticker or as_of != REPORT_DATE or currency != "ZMW":
            raise ValueError(f"Invalid date/currency/ticker in stock record: {ticker or 'UNKNOWN'}")
        if row.get("price") is None or row.get("change_pct") is None:
            raise ValueError(f"Incomplete price/change_pct for {ticker}")
        quotes.append((ticker, REPORT_DATE, float(row["price"]),
                       float(row["change_pct"]), int(row.get("volume") or 0)))

    idx = next((x for x in indices if str(x.get("trade_date")) == REPORT_DATE), None)
    if idx is None or idx.get("value") is None:
        raise ValueError("No index observation for the requested report date")
    if str(market.get("as_of", ""))[:10] != REPORT_DATE:
        raise ValueError("Market summary date does not match REPORT_DATE")

    DB.parent.mkdir(parents=True, exist_ok=True)
    with sqlite3.connect(DB) as con:
        con.execute("""CREATE TABLE IF NOT EXISTS daily_prices (
            ticker TEXT NOT NULL, date TEXT NOT NULL, price REAL NOT NULL,
            change REAL NOT NULL, volume INTEGER NOT NULL,
            PRIMARY KEY (ticker, date))""")
        con.execute("""CREATE TABLE IF NOT EXISTS daily_market_snapshot (
            date TEXT PRIMARY KEY, index_name TEXT, index_value REAL,
            index_change REAL, index_change_pct REAL, market_cap TEXT,
            gainers_count INTEGER, losers_count INTEGER, stocks_count INTEGER,
            source TEXT NOT NULL)""")
        con.executemany("""INSERT INTO daily_prices
            (ticker,date,price,change,volume) VALUES (?,?,?,?,?)
            ON CONFLICT(ticker,date) DO UPDATE SET
            price=excluded.price, change=excluded.change, volume=excluded.volume""", quotes)
        con.execute("""INSERT INTO daily_market_snapshot
            (date,index_name,index_value,index_change,index_change_pct,market_cap,
             gainers_count,losers_count,stocks_count,source)
            VALUES (?,?,?,?,?,?,?,?,?,?)
            ON CONFLICT(date) DO UPDATE SET
            index_name=excluded.index_name,index_value=excluded.index_value,
            index_change=excluded.index_change,index_change_pct=excluded.index_change_pct,
            market_cap=excluded.market_cap,gainers_count=excluded.gainers_count,
            losers_count=excluded.losers_count,stocks_count=excluded.stocks_count,
            source=excluded.source""",
            (REPORT_DATE, idx.get("name"), idx.get("value"), idx.get("change_points"),
             idx.get("change_pct"), market.get("market_cap"), market.get("gainers_count"),
             market.get("losers_count"), market.get("stocks_count"), "Mansa API"))
    print(f"Imported {len(quotes)} Mansa stock observations for {REPORT_DATE}")
    print(f"Index: {idx.get('name')} {idx.get('value')} ({idx.get('change_points')} points)")
    print("Note: daily-wrap store only; Excel LASI calculation/history was not modified.")


if __name__ == "__main__":
    main()
