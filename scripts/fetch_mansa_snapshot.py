"""Fetch a date-scoped, read-only Mansa snapshot; quarantine all responses."""
import json
import os
import sys
import urllib.error
import urllib.parse
import urllib.request
from pathlib import Path

BASE = "https://mansaapi.com"
API_PREFIX = "/api/v1"
TARGET = os.environ.get("REPORT_DATE", "").strip()
if not TARGET:
    raise SystemExit("REPORT_DATE is required; refusing to guess the market date")
OUT = Path("mansa_" + TARGET)
OUT.mkdir(exist_ok=True)
TOKEN_RAW = os.environ.get("MANSA_API_TOKEN", "")
# Copy/paste from some mobile/RTL interfaces can prepend U+200E/U+200F marks.
# These formatting controls are not part of an ASCII API key; remove them safely.
TOKEN_CLEANED = TOKEN_RAW.replace(chr(0x200e), "").replace(chr(0x200f), "")
TOKEN = TOKEN_CLEANED.strip()


def safe_unicode_diagnostic(exc, stage):
    return {
        "_request_error": "UnicodeEncodeError",
        "_stage": stage,
        "_encoding": exc.encoding,
        "_start": exc.start,
        "_end": exc.end,
        "_reason": exc.reason,
        # Never include the offending text: it may be part of the secret.
        "_offending_codepoints": [
            "U+%04X" % ord(ch) for ch in exc.object[exc.start:exc.end]
        ] if isinstance(exc.object, str) else [],
    }


def get(path):
    if not TOKEN:
        return {"_request_error": "MISSING_TOKEN", "_path": path}
    try:
        # HTTP header values must be ASCII-compatible. Fail before making a request
        # and report only code points, never the token itself.
        TOKEN.encode("ascii")
        url = BASE + API_PREFIX + path
        url.encode("ascii")
        req = urllib.request.Request(
            url,
            headers={
                "Accept": "application/json",
                "Authorization": "Bearer " + TOKEN,
                "User-Agent": "LuSE-Clever-Money/1.0",
            },
            method="GET",
        )
        with urllib.request.urlopen(req, timeout=30) as response:
            raw = response.read()
            status = response.status
        return {"_http_status": status, "_body": json.loads(raw.decode("utf-8"))}
    except UnicodeEncodeError as exc:
        result = safe_unicode_diagnostic(exc, "token_or_request_encoding")
        result["_path"] = path
        return result
    except urllib.error.HTTPError as exc:
        # Do not persist response bodies; they may contain account diagnostics.
        return {"_request_error": "HTTP_" + str(exc.code), "_path": path}
    except urllib.error.URLError as exc:
        return {
            "_request_error": "URL_ERROR",
            "_reason_type": type(exc.reason).__name__,
            "_path": path,
        }
    except (UnicodeDecodeError, json.JSONDecodeError) as exc:
        return {"_request_error": type(exc).__name__, "_path": path}
    except Exception as exc:
        return {"_request_error": type(exc).__name__, "_path": path}


def save(name, value):
    (OUT / (name + ".json")).write_text(
        json.dumps(value, indent=2, default=str), encoding="utf-8"
    )


if not TOKEN:
    token_status = {"status": "MISSING"}
else:
    try:
        TOKEN.encode("ascii")
        token_status = {"status": "ASCII_OK", "trimmed_outer_whitespace": TOKEN != TOKEN_RAW}
    except UnicodeEncodeError as exc:
        token_status = safe_unicode_diagnostic(exc, "environment_secret_preflight")

# Endpoints verified against the uploaded OpenAPI document.
stocks = get("/markets/exchanges/LUSE/stocks?limit=200")
indices = get("/markets/exchanges/LUSE/indices")
market = get("/markets/exchanges/LUSE")
forex = get("/markets/forex")
save("stocks", stocks)
save("indices", indices)
save("markets", market)
save("forex", forex)

def records(payload):
    if not isinstance(payload, dict) or payload.get("_request_error"):
        return []
    body = payload.get("_body", payload)
    if isinstance(body, list):
        return body
    if isinstance(body, dict):
        for key in ("data", "results", "stocks"):
            value = body.get(key)
            if isinstance(value, list):
                return value
            if isinstance(value, dict):
                nested = records(value)
                if nested:
                    return nested
    return []

rows = records(stocks)
tickers = sorted({
    str(row.get("ticker") or row.get("symbol") or row.get("code") or "").strip().upper()
    for row in rows if isinstance(row, dict)
} - {""})

history = {}
for ticker in tickers:
    query = urllib.parse.urlencode({
        "from": TARGET, "to": TARGET, "order": "asc", "limit": "100"
    })
    history[ticker] = get(
        "/markets/exchanges/LUSE/stocks/"
        + urllib.parse.quote(ticker, safe="")
        + "/history?" + query
    )
save("history_2026-12-11", history)

statuses = {
    "stocks": stocks.get("_request_error", "OK"),
    "indices": indices.get("_request_error", "OK"),
    "markets": market.get("_request_error", "OK"),
    "forex": forex.get("_request_error", "OK"),
    "history_errors": {
        ticker: value.get("_request_error")
        for ticker, value in history.items()
        if isinstance(value, dict) and value.get("_request_error")
    },
}
core_ok = all(statuses[key] == "OK" for key in ("stocks", "indices", "markets", "forex"))
history_ok = not statuses["history_errors"] and len(history) == len(tickers)
summary = {
    "report_date": TARGET,
    "base_url": BASE + API_PREFIX,
    "token_preflight": token_status,
    "stock_records": len(rows),
    "tickers": tickers,
    "endpoint_status": statuses,
    "history_tickers_requested": len(tickers),
    "retrieval_status": ("SUCCESS" if core_ok and history_ok else "PARTIAL" if core_ok else "FAILED"),
    "note": "Responses are quarantined; no workbook, SQLite database, or LASI calculation was modified.",
}
save("summary", summary)
print(json.dumps(summary, indent=2))
if not core_ok or not history_ok:
    sys.exit(1)
