# Mansa Market API integration (read-only / quarantine)

## Endpoints previously exercised
- `GET /api/v1/markets/exchanges/LUSE`
- `GET /api/v1/markets/exchanges/LUSE/stocks?limit=100`
- `GET /api/v1/markets/exchanges/LUSE/indices`
- Individual quote check: `GET /api/v1/markets/exchanges/LUSE/stocks/REIZ`

The earlier observed stock-list response contained 24 LuSE counters and fields including
`ticker`, `price`, `change`, `change_pct`, `volume`, `as_of`, and `currency`.
A previously observed REIZ detail response reported 0.11 ZMW. These are historical
observations, not a guarantee of current endpoint behaviour or a currency rule.

## Credentials
Set `MANSA_API_TOKEN` in the local environment or as a GitHub Actions repository
secret. Never commit the token, paste it into logs, or put it in a workbook. The
client sends it as a Bearer token and does not print request headers or response
bodies. No token is required by unit tests (they use a mocked transport).

## Safe operating model
`mansa_market_api.py` is deliberately separate from `luse_daily.py`. It reads
market, stock-list and index endpoints and exposes reconciliation helpers. It does
not write to SQLite, the Excel workbook, the LASI scenarios, or the existing source
data. Reconciliation results always set `approved_for_calculation=False`.

Compare by ticker and observation date. Review exchange, price, volume and currency
differences. Do not infer a currency conversion from a ticker or a prior observation.
In particular, a Mansa REIZ quote marked ZMW while another source labels REIZ USD
is a hard review flag; it must not be converted, backfilled, or silently accepted.
Confirm instrument denomination with an authoritative issuer/exchange source.

## Running
```bash
export MANSA_API_TOKEN="your-token"
python - <<'PY'
from mansa_market_api import MansaMarketClient
client = MansaMarketClient()
print(client.markets())
print(client.stocks(limit=100))
print(client.indices())
PY
```

Unit tests:
```bash
python -m unittest discover -s tests -v
```

Live API calls are intentionally not part of CI. CI uses mocked responses so it
cannot leak credentials, depend on network availability, or modify production data.


## Dashboard snapshot integration

The README-scoped dashboard integration is implemented by
`mansa_dashboard_integration.py`. It retrieves the LUSE exchange, stock-list and
indices snapshots, persists raw records and retrieval metadata to SQLite, compares
quotes to the existing `PowerBI_Prices` observations, and adds a separate
`Mansa Reconciliation` worksheet to the existing Excel workbook.

The current public Mansa documentation identifies `https://mansaapi.com` as the
base host, Bearer-token authentication, a maximum stock-list page size of 200 with
offset pagination, and the per-stock historical OHLCV endpoint as Professional
tier. The connector uses the documented base host. This integration does not call
the history endpoint; it records daily snapshots only. No historical prices are
fabricated.

All observations remain unapproved. The module does not modify `PowerBI_Prices`,
the LASI calculations, or source workbook. The REIZ flag is deliberately retained
even where both providers report the same currency: denomination must be checked
against authoritative LuSE/issuer evidence before conversion or approval.
