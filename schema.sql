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
