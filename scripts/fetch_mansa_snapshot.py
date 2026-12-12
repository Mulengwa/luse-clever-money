"""Fetch a date-scoped, read-only Mansa snapshot for LuSE; never alters project data."""
import json, os, sys, urllib.error, urllib.parse, urllib.request
from pathlib import Path

BASE = "https://mansaapi.com/api/v1"
TOKEN = os.environ.get("MANSA_API_TOKEN", "").strip()
TARGET = os.environ.get("REPORT_DATE", "2026-12-11")
OUT = Path("mansa_2026-12-11")
OUT.mkdir(exist_ok=True)

if not TOKEN:
    raise SystemExit("MANSA_API_TOKEN is not configured")

def get(path):
    req = urllib.request.Request(BASE + path, headers={
        "Accept": "application/json",
        "Authorization": "Bearer " + TOKEN,
        "User-Agent": "LuSE-Clever-Money/1.0"
    })
    try:
        with urllib.request.urlopen(req, timeout=30) as response:
            return json.loads(response.read().decode("utf-8"))
    except urllib.error.HTTPError as exc:
        # Do not print response bodies; they may contain sensitive diagnostics.
        return {"_request_error": "HTTP_" + str(exc.code), "_path": path}
    except Exception as exc:
        return {"_request_error": type(exc).__name__, "_path": path}

def save(name, value):
    (OUT / (name + ".json")).write_text(json.dumps(value, indent=2, default=str), encoding="utf-8")

stocks = get("/markets/exchanges/LUSE/stocks?limit=200")
indices = get("/markets/exchanges/LUSE/indices")
markets = get("/markets/exchanges/LUSE")
forex = get("/markets/forex")
save("stocks", stocks); save("indices", indices); save("markets", markets); save("forex", forex)

def records(payload):
    if isinstance(payload, list): return payload
    if isinstance(payload, dict):
        for k,v in payload.items():
            if k in ("data","results","stocks") and isinstance(v,list): return v
            if k in ("data","results") and isinstance(v,dict):
                got=records(v)
                if got: return got
    return []

rows=records(stocks)
tickers=sorted({str(x.get("ticker") or x.get("symbol") or x.get("code") or "").strip().upper() for x in rows} - {""})
history={}
for ticker in tickers:
    q=urllib.parse.urlencode({"from":TARGET,"to":TARGET,"order":"asc","limit":"100"})
    history[ticker]=get("/markets/exchanges/LUSE/stocks/"+urllib.parse.quote(ticker,safe="")+"/history?"+q)
save("history_2026-12-11", history)

summary={
 "report_date": TARGET,
 "base_url": BASE,
 "stock_records": len(rows),
 "tickers": tickers,
 "endpoint_status": {
   "stocks": stocks.get("_request_error","OK") if isinstance(stocks,dict) else "OK",
   "indices": indices.get("_request_error","OK") if isinstance(indices,dict) else "OK",
   "markets": markets.get("_request_error","OK") if isinstance(markets,dict) else "OK",
   "forex": forex.get("_request_error","OK") if isinstance(forex,dict) else "OK",
   "history_errors": {k:v.get("_request_error") for k,v in history.items() if isinstance(v,dict) and v.get("_request_error")}
 },
 "history_tickers_requested": len(tickers),
 "note": "Raw API responses are quarantined for review; no workbook, SQLite database, or LASI calculation was modified."
}
save("summary", summary)
print(json.dumps(summary, indent=2))

# Retrieval remains read-only: source data is quarantined pending date/currency validation.
