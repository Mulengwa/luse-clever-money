"""Build LuSE daily data and refresh the Clever Money Excel dashboard.

Typical use:
    python luse_daily.py

The script reads the source workbook, recalculates the daily datasets, and updates
Clever_Money_LuSE_Excel_Dashboard.xlsx in place. The visible dashboard and LASI
Trend sheets are refreshed as well as the data sheets used by Power BI/manual
analysis. Existing dashboard formatting, merged cells, and the LASI chart are
preserved.

Override paths when running from another folder:
    python luse_daily.py --source /path/to/source.xlsx \
        --dashboard /path/to/Clever_Money_LuSE_Excel_Dashboard.xlsx \
        --export /path/to/LuSE_Daily_Output.xlsx
"""

from __future__ import annotations

import argparse
import json
import os
import posixpath
import zipfile
import xml.etree.ElementTree as ET
from datetime import datetime, timezone
import sqlite3
import shutil
import tempfile
from pathlib import Path

import numpy as np
import pandas as pd
from openpyxl import load_workbook
from openpyxl.chart import Reference
from openpyxl.styles import PatternFill


DEFAULT_SOURCE = "LuSE_Market_Dashboard_Template.xlsx"
DEFAULT_DASHBOARD = "Clever_Money_LuSE_Excel_Dashboard.xlsx"
DEFAULT_EXPORT = "LuSE_Daily_Output.xlsx"
DEFAULT_DB = "luse_history.sqlite3"


def norm(df: pd.DataFrame) -> pd.DataFrame:
    df = df.copy()
    df.columns = [str(c).strip().lower().replace(" ", "").replace("_", "") for c in df.columns]
    return df


def pick(df: pd.DataFrame, options: list[str], required: bool = True) -> str | None:
    for option in options:
        if option in df.columns:
            return option
    if required:
        raise ValueError(f"Missing one of {options}. Found: {list(df.columns)}")
    return None


def standardise_prices(source: Path, sheet_name: str, priority: int) -> pd.DataFrame:
    df = norm(pd.read_excel(source, sheet_name=sheet_name))
    date_col = pick(df, ["date"])
    ticker_col = pick(df, ["ticker", "code", "symbol"])
    price_col = pick(df, ["price", "close", "closingprice"])
    volume_col = pick(df, ["volume", "vol"], required=False)
    prev_col = pick(df, ["previousclose", "prevclose", "previous"], required=False)
    out = pd.DataFrame(
        {
            "date": pd.to_datetime(df[date_col], errors="coerce"),
            "ticker": df[ticker_col].astype(str).str.strip().str.upper().replace({"REIZUSD": "REIZ"}),
            "price": pd.to_numeric(df[price_col], errors="coerce"),
            "volume": pd.to_numeric(df[volume_col], errors="coerce") if volume_col else 0,
            "prev": pd.to_numeric(df[prev_col], errors="coerce") if prev_col else np.nan,
            "priority": priority,
        }
    )
    return out.dropna(subset=["date", "price"])


def build_datasets(source: Path) -> dict[str, pd.DataFrame]:
    prices = pd.concat(
        [
            standardise_prices(source, "DailyPrices1", 1),
            standardise_prices(source, "All prices", 2),
        ],
        ignore_index=True,
    )

    index = norm(pd.read_excel(source, sheet_name="IndexHistory1"))
    master = norm(pd.read_excel(source, sheet_name="CompanyMaster"))

    fx = None
    fx_missing = True
    for fx_sheet in ["FXRates", "Sheet2"]:
        try:
            fx_try = norm(pd.read_excel(source, sheet_name=fx_sheet))
            fx_try["date"] = pd.to_datetime(fx_try[pick(fx_try, ["date"])], errors="coerce")
            rate_col = pick(fx_try, ["usdzmw", "fxrate", "rate"])
            fx_try = fx_try.rename(columns={rate_col: "usdzmw"})
            fx_try["usdzmw"] = pd.to_numeric(fx_try["usdzmw"], errors="coerce")
            fx_try = fx_try.dropna(subset=["date", "usdzmw"])[["date", "usdzmw"]]
            fx_try = fx_try.sort_values("date").drop_duplicates("date", keep="last")
            if not fx_try.empty:
                fx, fx_missing = fx_try, False
                break
        except Exception:
            continue

    master = master.rename(
        columns={
            pick(master, ["ticker"]): "ticker",
            pick(master, ["sharesoutstanding", "shares"]): "shares",
            pick(master, ["currency"]): "currency",
            pick(master, ["company", "name"]): "company",
            pick(master, ["sector"]): "sector",
        }
    )
    master["ticker"] = master["ticker"].astype(str).str.strip().str.upper()
    master["shares"] = pd.to_numeric(master["shares"], errors="coerce")
    prices = prices[prices["ticker"].isin(master["ticker"])].copy()

    index = index.rename(
        columns={
            pick(index, ["date"]): "date",
            pick(index, ["lasi", "index", "lasiindex", "close"]): "lasi",
        }
    )
    index["date"] = pd.to_datetime(index["date"], errors="coerce")
    index["lasi"] = pd.to_numeric(index["lasi"], errors="coerce")
    index = index.dropna(subset=["date"]).sort_values("date")

    i_mcap = pick(index, ["marketcapzmwbn", "marketcap", "marketcapitalization", "mcap"], required=False)
    if i_mcap:
        index["official_mcap"] = pd.to_numeric(index[i_mcap], errors="coerce")
        index.loc[index["official_mcap"] < 10000, "official_mcap"] *= 1e9
    else:
        index["official_mcap"] = np.nan

    prices = prices.merge(master[["ticker", "currency"]], on="ticker", how="left")
    if fx is not None:
        prices = prices.merge(fx, on="date", how="left")
    else:
        prices["usdzmw"] = np.nan
    prices["fx_required"] = prices["currency"].astype(str).str.upper().eq("USD")
    prices["fx_missing"] = prices["fx_required"] & prices["usdzmw"].isna()
    prices["price_zmw"] = np.where(
        prices["fx_required"], prices["price"] * prices["usdzmw"], prices["price"]
    )

    dates = index["date"].tolist()
    trading_days = sorted(index["date"].dropna().unique())
    prev_day = {d: trading_days[i - 1] for i, d in enumerate(trading_days) if i > 0}

    prev_obs = prices.dropna(subset=["prev"]).copy()
    prev_obs["date"] = prev_obs["date"].map(prev_day)
    prev_obs = prev_obs.dropna(subset=["date"])
    # Previous-close observations must use the FX rate for the previous
    # trading date, not the FX rate attached to the current source row.
    prev_obs = prev_obs.drop(columns=["usdzmw"], errors="ignore")
    if fx is not None:
        prev_obs = prev_obs.merge(fx, on="date", how="left")
    else:
        prev_obs["usdzmw"] = np.nan
    prev_obs["fx_required"] = prev_obs["currency"].astype(str).str.upper().eq("USD")
    prev_obs["fx_missing"] = prev_obs["fx_required"] & prev_obs["usdzmw"].isna()
    prev_obs["price"] = prev_obs["prev"]
    prev_obs["price_zmw"] = np.where(
        prev_obs["fx_required"], prev_obs["price"] * prev_obs["usdzmw"], prev_obs["price"]
    )
    prev_obs["volume"] = 0
    prev_obs["priority"] = 0

    prices = pd.concat([prices, prev_obs], ignore_index=True)
    prices = prices.sort_values(["date", "ticker", "priority"]).drop_duplicates(
        ["date", "ticker"], keep="last"
    )

    price_p = prices.pivot_table(index="date", columns="ticker", values="price_zmw", aggfunc="last").reindex(dates).ffill().bfill()
    vol_p = prices.pivot_table(index="date", columns="ticker", values="volume", aggfunc="sum").reindex(dates).fillna(0)
    raw_p = prices.pivot_table(index="date", columns="ticker", values="price", aggfunc="last").reindex(dates).ffill().bfill()

    shares = master.set_index("ticker")["shares"]
    tickers = [ticker for ticker in master["ticker"] if ticker in price_p.columns]
    price_p, vol_p, raw_p = price_p[tickers], vol_p[tickers], raw_p[tickers]

    mcap = price_p.mul(shares[tickers], axis=1)
    total_mcap = mcap.sum(axis=1)
    weight = mcap.div(total_mcap, axis=0)

    index_shares_a = shares.copy()
    index_shares_a["SHOP"] = 2_700_000
    index_shares_b = shares.copy()
    index_mcap_a = price_p.mul(index_shares_a[tickers], axis=1)
    index_mcap_b = price_p.mul(index_shares_b[tickers], axis=1)
    index_weight_a = index_mcap_a.div(index_mcap_a.sum(axis=1), axis=0)
    index_weight_b = index_mcap_b.div(index_mcap_b.sum(axis=1), axis=0)

    ret = price_p.pct_change(fill_method=None)
    lasi = index.set_index("date")["lasi"].reindex(dates)
    contrib_a = index_weight_a.shift(1).mul(ret, axis=0).mul(lasi.shift(1), axis=0)
    contrib_b = index_weight_b.shift(1).mul(ret, axis=0).mul(lasi.shift(1), axis=0)

    def long_df(df: pd.DataFrame, name: str) -> pd.DataFrame:
        # Explicitly select the legacy stack implementation so this remains
        # compatible with pandas versions where dropna=False is disallowed on
        # the new stack implementation.
        result = df.stack(future_stack=False, dropna=False).rename(name).reset_index()
        result.columns = ["date", "Ticker", name]
        return result

    out = long_df(price_p, "PriceZMW")
    out = out.merge(long_df(raw_p, "Price"), on=["date", "Ticker"])
    out = out.merge(long_df(vol_p, "Volume"), on=["date", "Ticker"])
    out = out.merge(long_df(mcap, "MarketCap"), on=["date", "Ticker"])
    out = out.merge(long_df(weight, "Weight"), on=["date", "Ticker"])
    out = out.merge(long_df(index_weight_a, "IndexWeight"), on=["date", "Ticker"])
    out = out.merge(long_df(index_weight_b, "IndexWeight_ScenarioB"), on=["date", "Ticker"])
    out = out.merge(long_df(ret, "Return"), on=["date", "Ticker"])
    out = out.merge(long_df(contrib_a, "ContributionPoints"), on=["date", "Ticker"])
    out = out.merge(long_df(contrib_b, "ContributionPoints_ScenarioB"), on=["date", "Ticker"])
    out = out.merge(
        master[["ticker", "company", "sector", "currency", "shares"]].rename(columns={"ticker": "Ticker"}),
        on="Ticker",
        how="left",
    )
    out = out.rename(columns={"date": "Date"}).sort_values(["Date", "Ticker"])
    out["Return_Safe"] = out["Return"].fillna(0)
    out["IsGainer"] = (out["Return_Safe"] > 0).astype(int)
    out["IsDecliner"] = (out["Return_Safe"] < 0).astype(int)
    out["IsUnchanged"] = (out["Return_Safe"] == 0).astype(int)
    include = master.set_index("ticker").get("includeincontribution")
    if include is not None:
        out["IncludeInContribution"] = out["Ticker"].map(include).fillna("Yes")
    else:
        out["IncludeInContribution"] = "Yes"
    out["Weight_Contribution"] = np.where(
        out["IncludeInContribution"].astype(str).str.lower().eq("yes"), out["IndexWeight"], 0
    )

    val = pd.DataFrame(
        {
            "Date": dates,
            "LASI": lasi.values,
            "LASIChange": lasi.diff().values,
            "SummedContribution": contrib_a.sum(axis=1).values,
            "SummedContribution_ScenarioB": contrib_b.sum(axis=1).values,
            "ComputedMarketCap": total_mcap.values,
            "OfficialMarketCap": index.set_index("date")["official_mcap"].reindex(dates).values,
        }
    )
    val["ContributionResidual"] = val["LASIChange"] - val["SummedContribution"]
    val["ContributionResidual_ScenarioB"] = val["LASIChange"] - val["SummedContribution_ScenarioB"]
    val["MarketCapDiffPct"] = (val["ComputedMarketCap"] / val["OfficialMarketCap"] - 1) * 100
    val["ResidualPctOfMove"] = (val["ContributionResidual"].abs() / val["LASIChange"].abs()).replace([np.inf, -np.inf], np.nan)
    fx_missing_by_date = prices.loc[prices["fx_missing"]].groupby("date").size()
    val["FXMissingObservations"] = val["Date"].map(fx_missing_by_date).fillna(0).astype(int)
    val["ResidualNote"] = np.select(
        [val["FXMissingObservations"] > 0, val["LASIChange"].isna(),
         val["ResidualPctOfMove"] <= 0.10, val["ResidualPctOfMove"] <= 0.50],
        ["Missing same-day FX – attribution incomplete", "Baseline / small move",
         "Within tolerance", "Moderate residual – use caution"],
        default="Material residual – do not over-claim",
    )

    latest_date = out["Date"].max()
    latest = out[out["Date"] == latest_date].sort_values("ContributionPoints", ascending=False)
    trend = val[["Date", "LASI", "LASIChange"]].copy()
    return {
        "PowerBI_Prices": out,
        "Contribution": latest,
        "Validation": val,
        "CompanyMaster": master,
        "FX_Diagnostics": prices.loc[prices["fx_required"]].groupby(["date", "ticker"], as_index=False).agg(
            FXRate=("usdzmw", "last"), MissingFX=("fx_missing", "max")
        ).rename(columns={"date": "Date", "ticker": "Ticker"}),
        "LASI Trend": trend,
        "_latest": latest,
        "_validation": val,
        "_fx_missing": fx_missing,
    }


def write_dataframe(ws, df: pd.DataFrame) -> None:
    """Replace sheet contents while retaining the worksheet object and its layout metadata."""
    # Unmerge only data sheets if a future template adds merged ranges there.
    for merged in list(ws.merged_cells.ranges):
        ws.unmerge_cells(str(merged))
    if ws.max_row:
        ws.delete_rows(1, ws.max_row)
    for col_idx, col_name in enumerate(df.columns, 1):
        ws.cell(1, col_idx, str(col_name))
    for row_idx, row in enumerate(df.itertuples(index=False, name=None), 2):
        for col_idx, value in enumerate(row, 1):
            if pd.isna(value):
                value = None
            elif isinstance(value, pd.Timestamp):
                value = value.to_pydatetime()
            ws.cell(row_idx, col_idx, value)
    ws.freeze_panes = "A2"
    ws.auto_filter.ref = ws.dimensions


def format_data_sheet(ws) -> None:
    header_fill = PatternFill("solid", fgColor="1F4E78")
    for cell in ws[1]:
        cell.font = cell.font.copy(bold=True, color="FFFFFF")
        cell.fill = header_fill
    for cell in ws["A"][1:]:
        if cell.value is not None and hasattr(cell.value, "year"):
            cell.number_format = "dd-mmm-yyyy"
    for row in ws.iter_rows(min_row=2):
        for cell in row:
            if isinstance(cell.value, float):
                cell.number_format = "0.0000"


def update_lasi_trend(ws, trend: pd.DataFrame) -> None:
    # Keep the title and chart; replace only the table below it.
    for row in range(3, ws.max_row + 1):
        for col in range(1, 4):
            ws.cell(row, col).value = None
    for col, name in enumerate(["Date", "LASI", "Change"], 1):
        ws.cell(3, col, name)
    for row_idx, row in enumerate(trend.itertuples(index=False, name=None), 4):
        for col_idx, value in enumerate(row, 1):
            ws.cell(row_idx, col_idx, None if pd.isna(value) else (value.to_pydatetime() if isinstance(value, pd.Timestamp) else value))
    ws["A1"] = "LASI History"
    for chart in ws._charts:
        if chart.series:
            chart.series[0].val.numRef.f = f"'LASI Trend'!$B$4:$B${len(trend) + 3}"
            chart.series[0].cat.numRef.f = f"'LASI Trend'!$A$4:$A${len(trend) + 3}"


def update_dashboard_sheet(ws, datasets: dict[str, pd.DataFrame]) -> None:
    latest = datasets["_latest"].copy()
    val = datasets["_validation"]
    latest_date = pd.Timestamp(latest["Date"].max())
    latest_val = val[val["Date"] == latest_date].iloc[0]
    previous_rows = val[val["Date"] < latest_date]
    previous_lasi = previous_rows.iloc[-1]["LASI"] if not previous_rows.empty else np.nan

    def number(value):
        return None if pd.isna(value) else float(value)

    latest = latest.sort_values("Return_Safe", ascending=False)
    gainers = latest[latest["Return_Safe"] > 0].head(5)
    decliners = latest[latest["Return_Safe"] < 0].sort_values("Return_Safe").head(5)
    drivers = latest[latest["IncludeInContribution"].astype(str).str.lower().eq("yes")].sort_values(
        "ContributionPoints", ascending=False
    ).head(9)

    advancers = int((latest["Return_Safe"] > 0).sum())
    decliners_count = int((latest["Return_Safe"] < 0).sum())
    unchanged = int((latest["Return_Safe"] == 0).sum())
    turnover = float((latest["Price"] * latest["Volume"]).fillna(0).sum())
    residual_note = str(latest_val["ResidualNote"])
    top_gainer = gainers.iloc[0] if not gainers.empty else None
    top_decliner = decliners.iloc[0] if not decliners.empty else None

    values = {
        "B5": number(latest_val["LASI"]), "D5": number(latest_val["LASIChange"]),
        "F5": number(previous_lasi), "H5": advancers, "J5": decliners_count,
        "B6": unchanged, "D6": turnover, "F6": number(latest_val["SummedContribution"]),
        "H6": number(latest_val["ContributionResidual"]), "J6": residual_note,
        "A2": f"Lusaka Securities Exchange Market Snapshot  |  Report date: {latest_date:%d %B %Y}",
        "A20": "Ticker", "B20": "Company", "C20": "Price", "D20": "Return %", "E20": "Contribution Pts", "F20": "Volume",
    }
    for address, value in values.items():
        ws[address] = value

    for row in range(10, 15):
        item = gainers.iloc[row - 10] if row - 10 < len(gainers) else None
        vals = [item.get("Ticker"), item.get("company"), number(item.get("Price")), number(item.get("Return_Safe")), number(item.get("ContributionPoints")), number(item.get("Volume"))] if item is not None else [None] * 6
        for col, value in enumerate(vals, 1): ws.cell(row, col, value)
    for row in range(21, 26):
        item = decliners.iloc[row - 21] if row - 21 < len(decliners) else None
        vals = [item.get("Ticker"), item.get("company"), number(item.get("Price")), number(item.get("Return_Safe")), number(item.get("ContributionPoints")), number(item.get("Volume"))] if item is not None else [None] * 6
        for col, value in enumerate(vals, 1): ws.cell(row, col, value)
    for row in range(10, 19):
        item = drivers.iloc[row - 10] if row - 10 < len(drivers) else None
        vals = [item.get("Ticker"), number(item.get("Return_Safe")), number(item.get("IndexWeight")), number(item.get("ContributionPoints")), "Yes"] if item is not None else [None] * 5
        for col, value in enumerate(vals, 8): ws.cell(row, col, value)

    ws["I20"], ws["J20"] = "Advancers", advancers
    ws["I21"], ws["J21"] = "Decliners", decliners_count
    ws["I22"], ws["J22"] = "Unchanged", unchanged
    ws["I23"], ws["J23"] = "Total stocks", len(latest)

    gainer_text = f"{top_gainer['Ticker']} ({top_gainer['Return_Safe']:.1%})" if top_gainer is not None else "none"
    decliner_text = f"{top_decliner['Ticker']} ({top_decliner['Return_Safe']:.1%})" if top_decliner is not None else "none"
    ws["A31"] = (
        f"What: LASI closed at {latest_val['LASI']:,.2f} ({latest_val['LASIChange']:+,.2f} pts). "
        f"Breadth: {advancers} advancers, {decliners_count} decliners, {unchanged} unchanged. "
        f"Top gainer: {gainer_text}. Top decliner: {decliner_text}. Residual note: {residual_note}. "
        "Why/So what: Write your interpretation here before posting to Clever Money."
    )

    for cell in ["B5", "D5", "F5", "F6", "H6"]:
        ws[cell].number_format = "#,##0.00;[Red]-#,##0.00"
    ws["D6"].number_format = '"ZMW "#,##0.00'
    for row in list(range(10, 15)) + list(range(21, 26)):
        ws.cell(row, 4).number_format = "0.00%"
        ws.cell(row, 5).number_format = "#,##0.00;[Red]-#,##0.00"
    for row in range(10, 19):
        ws.cell(row, 9).number_format = "0.00%"
        ws.cell(row, 10).number_format = "0.00%"
        ws.cell(row, 11).number_format = "#,##0.00;[Red]-#,##0.00"



def make_daily_dashboard_snapshot(datasets: dict[str, pd.DataFrame]) -> pd.DataFrame:
    """Create a durable, date-keyed snapshot of the dashboard's daily content."""
    latest = datasets["_latest"].copy()
    validation = datasets["_validation"]
    if latest.empty:
        return pd.DataFrame(columns=["Date", "LASI", "LASIChange", "Advancers", "Decliners",
                                     "Unchanged", "TurnoverZMW", "SummedContribution",
                                     "ContributionResidual", "ResidualNote", "TopGainersJSON",
                                     "TopDeclinersJSON", "ContributionDriversJSON"])
    report_date = pd.Timestamp(latest["Date"].max())
    row = validation.loc[pd.to_datetime(validation["Date"]) == report_date]
    if row.empty:
        raise ValueError(f"No validation record exists for dashboard date {report_date.date()}")
    v = row.iloc[-1]
    latest["Return_Safe"] = pd.to_numeric(latest["Return_Safe"], errors="coerce").fillna(0)
    gainers = latest[latest["Return_Safe"] > 0].sort_values("Return_Safe", ascending=False).head(5)
    decliners = latest[latest["Return_Safe"] < 0].sort_values("Return_Safe").head(5)
    drivers = latest[latest["IncludeInContribution"].astype(str).str.lower().eq("yes")].sort_values(
        "ContributionPoints", ascending=False).head(9)
    def records(frame):
        keep = [c for c in ["Ticker", "company", "Price", "Return_Safe", "Volume",
                            "IndexWeight", "ContributionPoints"] if c in frame.columns]
        clean = frame[keep].astype(object).where(pd.notna(frame[keep]), None)
        return json.dumps(clean.to_dict("records"), default=str, allow_nan=False)
    return pd.DataFrame([{
        "Date": report_date,
        "LASI": v.get("LASI"),
        "LASIChange": v.get("LASIChange"),
        "Advancers": int((latest["Return_Safe"] > 0).sum()),
        "Decliners": int((latest["Return_Safe"] < 0).sum()),
        "Unchanged": int((latest["Return_Safe"] == 0).sum()),
        "TurnoverZMW": float((pd.to_numeric(latest["Price"], errors="coerce") *
                              pd.to_numeric(latest["Volume"], errors="coerce")).fillna(0).sum()),
        "SummedContribution": v.get("SummedContribution"),
        "SummedContribution_ScenarioB": v.get("SummedContribution_ScenarioB"),
        "ContributionResidual": v.get("ContributionResidual"),
        "ContributionResidual_ScenarioB": v.get("ContributionResidual_ScenarioB"),
        "ResidualNote": v.get("ResidualNote"),
        "FXMissingObservations": v.get("FXMissingObservations", 0),
        "TopGainersJSON": records(gainers),
        "TopDeclinersJSON": records(decliners),
        "ContributionDriversJSON": records(drivers),
        "SnapshotVersion": "2-scenario-v1",
    }])


def persist_and_merge_history(datasets: dict[str, pd.DataFrame], db_path: Path) -> dict[str, pd.DataFrame]:
    """Upsert calculated history into SQLite and return the complete history.

    The source workbook may contain either a full history or only the latest
    import. SQLite is therefore the durable archive. Existing rows are kept,
    while a matching date/ticker (or date for index validation) is replaced by
    the newest calculation.
    """
    db_path.parent.mkdir(parents=True, exist_ok=True)
    backup_path = None
    if db_path.exists():
        stamp = datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%SZ")
        backup_path = db_path.with_name(f"{db_path.stem}.pre_update_{stamp}{db_path.suffix}")
        shutil.copy2(db_path, backup_path)
    table_specs = {
        "PowerBI_Prices": ("Date", "Ticker"),
        "Validation": ("Date",),
        "LASI Trend": ("Date",),
        "CompanyMaster": ("ticker",),
        "Daily_Dashboard_Snapshot": ("Date",),
        "FX_Diagnostics": ("Date", "Ticker"),
    }
    with sqlite3.connect(db_path) as con:
        con.execute(
            "CREATE TABLE IF NOT EXISTS _luse_metadata (key TEXT PRIMARY KEY, value TEXT NOT NULL)"
        )
        for table_name, (dedupe_col, *extra_cols) in table_specs.items():
            df = datasets[table_name].copy()
            sql_table = table_name.replace(" ", "_")
            for date_col in ["Date", "date", "sourcedate"]:
                if date_col in df.columns:
                    df[date_col] = pd.to_datetime(df[date_col], errors="coerce").dt.strftime("%Y-%m-%d %H:%M:%S")
            try:
                old = pd.read_sql_query(f'SELECT * FROM "{sql_table}"', con)
            except Exception:
                old = pd.DataFrame(columns=df.columns)
            for date_col in ["Date", "date", "sourcedate"]:
                if date_col in old.columns:
                    old[date_col] = old[date_col].astype(str)
            if not old.empty:
                for col in df.columns:
                    if col not in old.columns:
                        old[col] = np.nan
                old = old[df.columns]
                combined = pd.concat([old, df], ignore_index=True)
            else:
                combined = df
            if dedupe_col in combined.columns:
                keys = [dedupe_col] + extra_cols
                combined = combined.drop_duplicates(keys, keep="last")
            combined = combined.sort_values([c for c in keys if c in combined.columns]).reset_index(drop=True)
            combined.to_sql(sql_table, con, if_exists="replace", index=False)
        # Recreate indexes after pandas' replace-table writes, which otherwise
        # drop the old indexes as a side effect.
        con.executescript("""
            CREATE INDEX IF NOT EXISTS idx_powerbi_prices_date_ticker ON PowerBI_Prices(Date, Ticker);
            CREATE INDEX IF NOT EXISTS idx_powerbi_prices_date ON PowerBI_Prices(Date);
            CREATE INDEX IF NOT EXISTS idx_validation_date ON Validation(Date);
            CREATE INDEX IF NOT EXISTS idx_lasi_trend_date ON LASI_Trend(Date);
            CREATE INDEX IF NOT EXISTS idx_company_master_ticker ON CompanyMaster(ticker);
            CREATE INDEX IF NOT EXISTS idx_fx_diagnostics_date_ticker ON FX_Diagnostics(Date, Ticker);
            CREATE INDEX IF NOT EXISTS idx_daily_dashboard_snapshot_date ON Daily_Dashboard_Snapshot(Date);
        """)
        con.execute(
            "INSERT INTO _luse_metadata(key, value) VALUES('last_run_utc', datetime('now')) "
            "ON CONFLICT(key) DO UPDATE SET value=excluded.value"
        )

    # Read the merged tables back so the workbook receives all dates, not only
    # the rows present in today's source workbook.
    merged = dict(datasets)
    with sqlite3.connect(db_path) as con:
        for table_name in table_specs:
            sql_table = table_name.replace(" ", "_")
            merged[table_name] = pd.read_sql_query(f'SELECT * FROM "{sql_table}"', con)
    for table_name in ["PowerBI_Prices", "Validation", "LASI Trend", "Daily_Dashboard_Snapshot", "FX_Diagnostics"]:
        if "Date" in merged[table_name].columns:
            merged[table_name]["Date"] = pd.to_datetime(merged[table_name]["Date"], errors="coerce")
    latest_date = merged["PowerBI_Prices"]["Date"].max()
    merged["_latest"] = merged["PowerBI_Prices"][
        merged["PowerBI_Prices"]["Date"] == latest_date
    ].sort_values("ContributionPoints", ascending=False)
    merged["Contribution"] = merged["_latest"].copy()
    merged["_validation"] = merged["Validation"].copy()
    return merged



def _worksheet_xml_paths(archive: zipfile.ZipFile) -> dict[str, str]:
    """Map worksheet titles to ZIP members without relying on sheet numbering."""
    ns = {
        "main": "http://schemas.openxmlformats.org/spreadsheetml/2006/main",
        "rel": "http://schemas.openxmlformats.org/officeDocument/2006/relationships",
        "pkg": "http://schemas.openxmlformats.org/package/2006/relationships",
    }
    workbook = ET.fromstring(archive.read("xl/workbook.xml"))
    rels = ET.fromstring(archive.read("xl/_rels/workbook.xml.rels"))
    targets = {r.attrib["Id"]: r.attrib["Target"] for r in rels.findall("pkg:Relationship", ns)}
    result = {}
    for sheet in workbook.findall("main:sheets/main:sheet", ns):
        target = targets.get(sheet.attrib.get("{%s}id" % ns["rel"]))
        if target:
            member = target.lstrip("/") if target.startswith("/") else posixpath.normpath(posixpath.join("xl", target))
            result[sheet.attrib["name"]] = member
    return result


def preserve_worksheet_extensions(original_path: Path, refreshed_path: Path) -> int:
    """Restore worksheet extLst XML that openpyxl does not understand.

    This specifically protects Excel extensions such as x14 conditional-formatting
    rules while allowing the supported cells/charts to be refreshed normally.
    """
    with zipfile.ZipFile(original_path, "r") as original:
        original_paths = _worksheet_xml_paths(original)
        extensions = {}
        for title, member in original_paths.items():
            if member not in original.namelist():
                continue
            root = ET.fromstring(original.read(member))
            ext = root.find("{http://schemas.openxmlformats.org/spreadsheetml/2006/main}extLst")
            if ext is not None:
                extensions[title] = ET.tostring(ext, encoding="utf-8")
    if not extensions:
        return 0

    temp_zip = refreshed_path.with_suffix(".preserve.xlsx")
    restored = 0
    try:
        with zipfile.ZipFile(refreshed_path, "r") as source, zipfile.ZipFile(temp_zip, "w", zipfile.ZIP_DEFLATED) as target:
            refreshed_paths = _worksheet_xml_paths(source)
            replacements = {}
            for title, member in refreshed_paths.items():
                if title not in extensions or member not in source.namelist():
                    continue
                root = ET.fromstring(source.read(member))
                tag = "{http://schemas.openxmlformats.org/spreadsheetml/2006/main}extLst"
                if root.find(tag) is None:
                    root.append(ET.fromstring(extensions[title]))
                    replacements[member] = ET.tostring(root, encoding="utf-8", xml_declaration=True)
                    restored += 1
            for item in source.infolist():
                data = replacements.get(item.filename)
                if data is None:
                    data = source.read(item.filename)
                target.writestr(item, data)
        os.replace(temp_zip, refreshed_path)
    finally:
        if temp_zip.exists():
            temp_zip.unlink()
    return restored


def save_dashboard(dashboard_path: Path, datasets: dict[str, pd.DataFrame], export_path: Path | None) -> None:
    if not dashboard_path.exists():
        raise FileNotFoundError(f"Dashboard workbook not found: {dashboard_path}")

    with tempfile.NamedTemporaryFile(prefix="luse_dashboard_", suffix=".xlsx", delete=False, dir=dashboard_path.parent) as tmp:
        temp_path = Path(tmp.name)
    try:
        shutil.copy2(dashboard_path, temp_path)
        wb = load_workbook(temp_path)
        for sheet_name in ["PowerBI_Prices", "Contribution", "Validation", "CompanyMaster", "FX_Diagnostics"]:
            if sheet_name not in wb.sheetnames:
                wb.create_sheet(sheet_name)
            write_dataframe(wb[sheet_name], datasets[sheet_name])
            format_data_sheet(wb[sheet_name])
        update_lasi_trend(wb["LASI Trend"], datasets["LASI Trend"])
        update_dashboard_sheet(wb["Daily Dashboard"], datasets)
        wb.calculation.fullCalcOnLoad = True
        wb.calculation.forceFullCalc = True
        wb.save(temp_path)
        preserve_worksheet_extensions(dashboard_path, temp_path)
        os.replace(temp_path, dashboard_path)

        if export_path:
            export_path.parent.mkdir(parents=True, exist_ok=True)
            shutil.copy2(dashboard_path, export_path)
    finally:
        if temp_path.exists():
            temp_path.unlink()


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--source", type=Path, default=Path(os.getenv("LUSE_SOURCE", DEFAULT_SOURCE)), help="Raw LuSE source workbook")
    parser.add_argument("--dashboard", type=Path, default=Path(os.getenv("LUSE_DASHBOARD", DEFAULT_DASHBOARD)), help="Dashboard workbook to refresh in place")
    parser.add_argument("--db", type=Path, default=Path(os.getenv("LUSE_DB", DEFAULT_DB)), help="SQLite history database")
    parser.add_argument("--export", type=Path, default=None, help="Optional separate copy of the refreshed dashboard")
    return parser.parse_args()


def main() -> None:
    args = parse_args()
    datasets = build_datasets(args.source)
    datasets["Daily_Dashboard_Snapshot"] = make_daily_dashboard_snapshot(datasets)
    datasets = persist_and_merge_history(datasets, args.db)
    save_dashboard(args.dashboard, datasets, args.export)
    val = datasets["_validation"]
    latest = datasets["_latest"]
    latest_date = latest["Date"].max()
    print(f"Tickers included: {latest['Ticker'].nunique()}")
    print(val.tail(5).to_string(index=False))
    print(f"\nDashboard refreshed: {args.dashboard}")
    print(f"SQLite history database: {args.db}")
    print("Daily dashboard snapshot upserted to SQLite: Daily_Dashboard_Snapshot")
    if args.export:
        print(f"Separate export written: {args.export}")
    if datasets["_fx_missing"]:
        print("\nWARNING: No usable FX rate found for USD-denominated securities; affected converted prices and contributions are unavailable.")
    print(f"Latest report date: {pd.Timestamp(latest_date):%d %B %Y}")


if __name__ == "__main__":
    main()
