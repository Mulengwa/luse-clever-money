import json
import sqlite3
import tempfile
import unittest
from pathlib import Path

from mansa_dashboard_integration import SCHEMA, reconcile, persist, update_workbook
from openpyxl import Workbook, load_workbook

class MansaIntegrationTests(unittest.TestCase):
    def test_reconciliation_flags_reiz_and_missing_fields(self):
        rows = reconcile(
            [{"ticker":"REIZ","price":"0.12","currency":"ZMW","exchange":"LUSE","as_of":"2026-12-11"},
             {"ticker":"PUMA","price":None,"volume":None,"currency":"ZMW","exchange":"LUSE","as_of":"2026-12-11"}],
            [{"ticker":"REIZ","date":"2026-12-11","price":"0.12","volume":10,"currency":"USD"},
             {"ticker":"PUMA","date":"2026-12-11","price":"5.9","volume":None,"currency":"ZMW"}])
        reiz = next(x for x in rows if x["ticker"]=="REIZ")
        self.assertIn("REIZ_CURRENCY_REQUIRES_AUTHORITATIVE_REVIEW", reiz["flags"])
        self.assertEqual(reiz["status"], "REQUIRES_MANUAL_REVIEW")
        puma = next(x for x in rows if x["ticker"]=="PUMA")
        self.assertIn("MISSING_MANSA_PRICE", puma["flags"])
        self.assertIn("MISSING_MANSA_VOLUME", puma["flags"])


    def test_reads_production_pricezmw_schema(self):
        from mansa_dashboard_integration import _local_rows
        with tempfile.TemporaryDirectory() as d:
            db=Path(d)/"history.sqlite3"
            with sqlite3.connect(db) as con:
                con.execute("CREATE TABLE PowerBI_Prices(Date TEXT,Ticker TEXT,PriceZMW REAL,Volume REAL)")
                con.execute("INSERT INTO PowerBI_Prices VALUES('2026-12-11','PUMA',5.9,100)")
                con.row_factory=sqlite3.Row
                rows=_local_rows(con)
            self.assertEqual(len(rows),1)
            self.assertEqual(rows[0]["price"],5.9)
            self.assertIsNone(rows[0]["currency"])

    def test_persist_quarantines_and_workbook_sheet(self):
        with tempfile.TemporaryDirectory() as d:
            db=Path(d)/"history.sqlite3"
            book=Path(d)/"dashboard.xlsx"
            wb=Workbook(); wb.active.title="Daily Dashboard"; wb.save(book); wb.close()
            with sqlite3.connect(db) as con:
                con.executescript(SCHEMA)
                con.execute("CREATE TABLE PowerBI_Prices(Date TEXT,Ticker TEXT,Price REAL,Volume REAL,currency TEXT)")
                con.execute("INSERT INTO PowerBI_Prices VALUES('2026-12-11','PUMA',5.9,100,'ZMW')")
            stocks=[{"ticker":"PUMA","price":"5.9","volume":100,"currency":"ZMW","exchange":"LUSE","as_of":"2026-12-11"}]
            run_id, results=persist(db,stocks,[],[],[],[],[])
            self.assertEqual(results[0]["status"],"MATCHED")
            update_workbook(book,results,"2026-12-12T00:00:00+00:00")
            wb=load_workbook(book, data_only=True)
            self.assertIn("Mansa Reconciliation",wb.sheetnames)
            self.assertEqual(wb["Mansa Reconciliation"]["K4"].value,"NO")
            wb.close()
            with sqlite3.connect(db) as con:
                self.assertEqual(con.execute("SELECT COUNT(*) FROM Mansa_Observations").fetchone()[0],1)
                self.assertEqual(con.execute("SELECT approved_for_calculation FROM Mansa_Reconciliation").fetchone()[0],0)
                self.assertEqual(con.execute("SELECT COUNT(*) FROM PowerBI_Prices").fetchone()[0],1)

if __name__=="__main__":
    unittest.main()
