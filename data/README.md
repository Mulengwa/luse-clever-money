# 11 December 2026 LuSE source snapshot

This folder stores the 11 December 2026 session figures supplied for the LuSE Clever Money project.

Files:
- `luse_prices_2026-12-11.csv`: one row per counter. `RowVolumeTimesCloseEstimate` is strictly a calculated estimate; `OfficialTurnover` is populated only where an official counter-level figure was supplied. Blank official turnover means **not supplied**, not zero.
- `market_summary_2026-12-11.json`: official session headline figures and explicit quality warnings.

## Controls

- Use LASI **23,645.08** for 11 December 2026. The value 24,566.21 is the 10 December close and must not be assigned to 11 December.
- Preserve official total turnover separately: ZMW 835,436.92 for Kwacha counters and USD 179.33 for REIZUSD.
- Never replace official turnover with volume multiplied by closing price. The latter is retained only as a row-level estimate.
- Known counter-level official turnover supplied: CECZ ZMW 401,553.69; BATA ZMW 6,484.90; REIZUSD USD 179.33. Other counter-level official turnover values are intentionally blank because they were not provided.
- REIZUSD volume-times-close estimate is USD 183.72; official turnover is USD 179.33. Do not convert REIZUSD to ZMW without a validated same-day FX rate.
- KLRE is the highest-volume counter (38,070), followed by CECZ (31,922), ZMBF (13,097), and PUMA (9,629).
- AECI and BATA were unchanged on 11 December; aggregator percentage changes attributed to those counters belong to earlier sessions.
- FARM and MAFS had no trades; retain their closing prices, but do not infer a traded price move.
- ZSUG fell 24.94% to ZMW 50.26. Do not claim its exact LASI point contribution until constituent weights and official index methodology are validated.

## Provenance and integration status

These values are a user-supplied transcription of the LuSE official trade summary. The repository commit preserves that supplied source snapshot and its caveats; it does not independently authenticate the source document.

The CSV/JSON are auditable source records. They are **not yet an assertion that the Excel dashboard or SQLite history has been refreshed**. The existing workbook pipeline currently reads the specified Excel source workbook. A controlled import adapter and end-to-end workbook/SQLite regression run are required before describing this date as integrated into the dashboard and durable history.
