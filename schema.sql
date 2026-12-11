-- Reference schema for the LuSE history database.
-- The Python script creates/rebuilds the calculated tables automatically with
-- the exact columns produced by the current calculation pipeline.

CREATE TABLE IF NOT EXISTS _luse_metadata (
    key TEXT PRIMARY KEY,
    value TEXT NOT NULL
);

-- Minimal table definitions allow this file to run before the first Python
-- import. The Python script later replaces these tables with the full columns
-- produced by its calculation pipeline.
CREATE TABLE IF NOT EXISTS PowerBI_Prices (
    Date TEXT NOT NULL,
    Ticker TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS Validation (Date TEXT NOT NULL);
CREATE TABLE IF NOT EXISTS LASI_Trend (Date TEXT NOT NULL);
CREATE TABLE IF NOT EXISTS CompanyMaster (ticker TEXT NOT NULL);

CREATE INDEX IF NOT EXISTS idx_powerbi_prices_date_ticker
    ON PowerBI_Prices(Date, Ticker);

CREATE INDEX IF NOT EXISTS idx_powerbi_prices_date
    ON PowerBI_Prices(Date);

CREATE INDEX IF NOT EXISTS idx_validation_date
    ON Validation(Date);

CREATE INDEX IF NOT EXISTS idx_lasi_trend_date
    ON LASI_Trend(Date);

CREATE INDEX IF NOT EXISTS idx_company_master_ticker
    ON CompanyMaster(ticker);

-- Useful inspection queries:
-- SELECT MIN(Date), MAX(Date), COUNT(*) FROM PowerBI_Prices;
-- SELECT Date, COUNT(*) FROM PowerBI_Prices GROUP BY Date ORDER BY Date DESC;
-- SELECT Date, Ticker, COUNT(*) FROM PowerBI_Prices GROUP BY Date, Ticker HAVING COUNT(*) > 1;


-- Daily FX audit trail for USD-denominated observations (including REIZ).
CREATE TABLE IF NOT EXISTS FX_Diagnostics (
    Date TEXT NOT NULL,
    Ticker TEXT NOT NULL,
    usdzmw REAL,
    fx_missing INTEGER NOT NULL,
    PRIMARY KEY (Date, Ticker)
);
CREATE INDEX IF NOT EXISTS idx_fx_diagnostics_date_ticker
    ON FX_Diagnostics(Date, Ticker);

-- One durable snapshot per report date. JSON columns preserve the dashboard's
-- ranked lists so prior daily dashboards can be reconstructed and reviewed.
CREATE TABLE IF NOT EXISTS Daily_Dashboard_Snapshot (
    Date TEXT PRIMARY KEY NOT NULL,
    LASI REAL,
    LASIChange REAL,
    Advancers INTEGER,
    Decliners INTEGER,
    Unchanged INTEGER,
    TurnoverZMW REAL,
    SummedContribution REAL,
    SummedContribution_ScenarioB REAL,
    ContributionResidual REAL,
    ContributionResidual_ScenarioB REAL,
    ResidualNote TEXT,
    FXMissingObservations INTEGER,
    TopGainersJSON TEXT,
    TopDeclinersJSON TEXT,
    ContributionDriversJSON TEXT,
    SnapshotVersion TEXT
);
CREATE INDEX IF NOT EXISTS idx_daily_dashboard_snapshot_date
    ON Daily_Dashboard_Snapshot(Date);
