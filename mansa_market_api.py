"""Read-only Mansa Market API client and source reconciliation helpers.

This module deliberately does not write into the LuSE calculation pipeline.
API credentials are read from MANSA_API_TOKEN and are never logged or returned.
"""
from __future__ import annotations

import json
import os
import urllib.error
import urllib.parse
import urllib.request
from dataclasses import asdict, dataclass
from datetime import date, datetime
from decimal import Decimal, InvalidOperation
from typing import Any, Callable

BASE_URL = "https://mansaapi.com/api/v1"
DEFAULT_TIMEOUT = 20


class MansaAPIError(RuntimeError):
    """Safe API error; request credentials and response secrets are not included."""


@dataclass(frozen=True)
class MansaQuote:
    ticker: str
    price: Decimal | None
    change: Decimal | None
    change_pct: Decimal | None
    volume: int | None
    as_of: str | None
    currency: str | None
    exchange: str | None
    source: str = "Mansa Market API"


def _decimal(value: Any) -> Decimal | None:
    if value is None or value == "":
        return None
    try:
        return Decimal(str(value).replace(",", "").strip())
    except (InvalidOperation, ValueError):
        return None


def _records(payload: Any) -> list[dict[str, Any]]:
    """Accept common API envelope shapes without guessing field meanings."""
    if isinstance(payload, list):
        return [x for x in payload if isinstance(x, dict)]
    if not isinstance(payload, dict):
        raise MansaAPIError("Unexpected API response shape")
    for key in ("data", "results", "stocks", "markets", "indices"):
        value = payload.get(key)
        if isinstance(value, list):
            return [x for x in value if isinstance(x, dict)]
        if isinstance(value, dict):
            nested = _records(value)
            if nested:
                return nested
    # A single quote/market object is valid for detail endpoints.
    if any(k in payload for k in ("ticker", "symbol", "code", "exchange")):
        return [payload]
    raise MansaAPIError("API response did not contain a recognised data collection")


class MansaMarketClient:
    """Small read-only client. Inject transport in tests; no API calls on import."""

    def __init__(
        self,
        token: str | None = None,
        base_url: str = BASE_URL,
        timeout: int = DEFAULT_TIMEOUT,
        opener: Callable[..., Any] | None = None,
    ) -> None:
        self._token = token if token is not None else os.getenv("MANSA_API_TOKEN")
        self.base_url = base_url.rstrip("/")
        self.timeout = timeout
        self._opener = opener or urllib.request.urlopen

    def _get(self, path: str) -> Any:
        if not self._token:
            raise MansaAPIError("MANSA_API_TOKEN is not configured")
        url = self.base_url + path
        request = urllib.request.Request(
            url,
            headers={
                "Accept": "application/json",
                "Authorization": f"Bearer {self._token}",
                "User-Agent": "LuSE-Clever-Money/1.0",
            },
            method="GET",
        )
        try:
            with self._opener(request, timeout=self.timeout) as response:
                raw = response.read()
            return json.loads(raw.decode("utf-8"))
        except urllib.error.HTTPError as exc:
            raise MansaAPIError(f"Mansa API returned HTTP {exc.code}") from None
        except (urllib.error.URLError, TimeoutError, OSError):
            raise MansaAPIError("Mansa API request failed; check connectivity and endpoint") from None
        except (UnicodeDecodeError, json.JSONDecodeError):
            raise MansaAPIError("Mansa API returned invalid JSON") from None

    def markets(self) -> list[dict[str, Any]]:
        return _records(self._get("/markets/exchanges/LUSE"))

    def stocks(self, limit: int = 200) -> list[dict[str, Any]]:
        """Return the full paginated LuSE stock list (API caps page size at 200)."""
        if not 1 <= limit <= 200:
            raise ValueError("limit must be between 1 and 200")
        rows: list[dict[str, Any]] = []
        offset = 0
        while True:
            payload = self._get(f"/markets/exchanges/LUSE/stocks?limit={limit}&offset={offset}")
            page = _records(payload)
            rows.extend(page)
            meta = payload.get("meta", {}) if isinstance(payload, dict) else {}
            count = meta.get("count") if isinstance(meta, dict) else None
            if len(page) < limit or (count is not None and len(rows) >= int(count)):
                break
            offset += len(page)
        unique: dict[str, dict[str, Any]] = {}
        for row in rows:
            ticker = str(row.get("ticker") or row.get("symbol") or row.get("code") or "").upper()
            if ticker:
                unique[ticker] = row
        return list(unique.values()) if unique else rows

    def stock_history(self, ticker: str, from_date: str, to_date: str) -> list[dict[str, Any]]:
        """Return daily OHLCV points for one LuSE ticker in an explicit date window.

        Mansa documents this endpoint as a Pro-tier feature. The returned
        records retain the requested ticker and response currency/exchange.
        """
        for value in (from_date, to_date):
            try:
                date.fromisoformat(value)
            except ValueError:
                raise ValueError("History dates must use YYYY-MM-DD") from None
        if from_date > to_date:
            raise ValueError("from_date must not be later than to_date")
        code = urllib.parse.quote(ticker.strip().upper(), safe="")
        query = urllib.parse.urlencode({"from": from_date, "to": to_date, "order": "asc", "limit": 20000})
        payload = self._get(f"/markets/exchanges/LUSE/stocks/{code}/history?{query}")
        if not isinstance(payload, dict):
            raise MansaAPIError(f"Unexpected history response for {ticker}")
        data = payload.get("data", payload)
        if isinstance(data, dict):
            points = data.get("points") or data.get("history") or data.get("prices")
            currency = data.get("currency")
            exchange = data.get("exchange") or "LUSE"
        else:
            points, currency, exchange = data, None, "LUSE"
        if not isinstance(points, list):
            raise MansaAPIError(f"History response for {ticker} contains no daily points")
        output = []
        for point in points:
            if not isinstance(point, dict):
                continue
            day = point.get("date") or point.get("trade_date") or point.get("as_of")
            if not day:
                continue
            output.append({
                **point, "ticker": ticker.strip().upper(), "date": str(day)[:10],
                "as_of": str(day)[:10], "price": point.get("close") or point.get("adj_close"),
                "currency": point.get("currency") or currency,
                "exchange": point.get("exchange") or exchange,
            })
        return output

    def indices(self) -> list[dict[str, Any]]:
        return _records(self._get("/markets/exchanges/LUSE/indices"))

    def forex(self) -> list[dict[str, Any]]:
        """Return the current Mansa forex snapshot when enabled for this key."""
        return _records(self._get("/markets/forex"))

    def quote(self, ticker: str) -> list[dict[str, Any]]:
        code = urllib.parse.quote(ticker.strip().upper(), safe="")
        return _records(self._get(f"/markets/exchanges/LUSE/stocks/{code}"))

    @staticmethod
    def normalise_quote(row: dict[str, Any]) -> MansaQuote:
        ticker = str(row.get("ticker") or row.get("symbol") or row.get("code") or "").strip().upper()
        if not ticker:
            raise MansaAPIError("Quote record is missing its ticker")
        volume = row.get("volume")
        try:
            volume_value = int(Decimal(str(volume))) if volume not in (None, "") else None
        except (InvalidOperation, ValueError, TypeError, OverflowError):
            volume_value = None
        return MansaQuote(
            ticker=ticker,
            price=_decimal(row.get("price") or row.get("last_price") or row.get("close")),
            change=_decimal(row.get("change")),
            change_pct=_decimal(row.get("change_pct") or row.get("change_percent")),
            volume=volume_value,
            as_of=str(row.get("as_of") or row.get("updated_at") or row.get("date") or "") or None,
            currency=str(row.get("currency") or "").strip().upper() or None,
            exchange=str(row.get("exchange") or row.get("exchange_code") or "").strip().upper() or None,
        )


def reconcile_quotes(
    mansa_rows: list[dict[str, Any]],
    local_rows: list[dict[str, Any]],
    *,
    expected_exchange: str = "LUSE",
    tolerance: Decimal = Decimal("0.000001"),
) -> list[dict[str, Any]]:
    """Compare sources by ticker and date; never modifies either input."""
    local = {}
    for row in local_rows:
        ticker = str(row.get("ticker") or row.get("Ticker") or "").strip().upper()
        as_of = str(row.get("date") or row.get("Date") or row.get("as_of") or "")[:10]
        if ticker:
            local[(ticker, as_of)] = row
    results = []
    for raw in mansa_rows:
        quote = MansaMarketClient.normalise_quote(raw)
        as_of = (quote.as_of or "")[:10]
        counterpart = local.get((quote.ticker, as_of))
        flags = []
        if quote.exchange and quote.exchange != expected_exchange:
            flags.append("EXCHANGE_MISMATCH")
        if quote.currency != "ZMW":
            flags.append("MANSA_CURRENCY_NOT_ZMW")
        if quote.ticker == "REIZ" and quote.currency == "ZMW":
            flags.append("REIZ_CURRENCY_CONFLICT_REQUIRES_SOURCE_REVIEW")
        if counterpart is None:
            flags.append("NO_MATCHING_LOCAL_OBSERVATION")
            local_price = None
            local_currency = None
            local_volume = None
        else:
            local_price = _decimal(counterpart.get("price") or counterpart.get("Price"))
            local_currency = str(counterpart.get("currency") or counterpart.get("Currency") or "").strip().upper() or None
            raw_volume = counterpart.get("volume") if "volume" in counterpart else counterpart.get("Volume")
            try:
                local_volume = int(raw_volume) if raw_volume not in (None, "") else None
            except (TypeError, ValueError):
                local_volume = None
            if local_price is not None and quote.price is not None and abs(local_price - quote.price) > tolerance:
                flags.append("PRICE_MISMATCH")
            if local_currency and quote.currency and local_currency != quote.currency:
                flags.append("CURRENCY_MISMATCH")
            if local_volume is not None and quote.volume is not None and local_volume != quote.volume:
                flags.append("VOLUME_MISMATCH")
        results.append({
            **asdict(quote),
            "date": as_of,
            "local_price": str(local_price) if local_price is not None else None,
            "local_currency": local_currency,
            "local_volume": local_volume,
            "status": "REVIEW_REQUIRED" if flags else "MATCH",
            "flags": flags,
            "approved_for_calculation": False,
        })
    return results
