import unittest
from decimal import Decimal
from unittest.mock import Mock

from mansa_market_api import MansaAPIError, MansaMarketClient, reconcile_quotes


class FakeResponse:
    def __init__(self, payload):
        import json
        self.raw = json.dumps(payload).encode()
    def __enter__(self): return self
    def __exit__(self, *args): return False
    def read(self): return self.raw


class MansaClientTests(unittest.TestCase):
    def test_known_endpoints_and_auth_header(self):
        calls = []
        def opener(request, timeout):
            calls.append((request.full_url, request.headers, timeout))
            if request.full_url.endswith("/markets/exchanges/LUSE"):
                return FakeResponse({"data": [{"exchange": "LUSE"}]})
            if "/stocks?limit=100" in request.full_url:
                return FakeResponse({"data": [{"ticker": "REIZ", "price": "0.11", "currency": "ZMW"}]})
            return FakeResponse({"data": [{"ticker": "LASI", "value": "100"}]})
        client = MansaMarketClient(token="test-secret", opener=opener)
        self.assertEqual(client.markets()[0]["exchange"], "LUSE")
        self.assertEqual(client.stocks()[0]["ticker"], "REIZ")
        self.assertEqual(client.indices()[0]["ticker"], "LASI")
        self.assertEqual(len(calls), 3)
        self.assertTrue(all(h.get("Authorization") == "Bearer test-secret" for _, h, _ in calls))

    def test_missing_token_fails_closed(self):
        with self.assertRaisesRegex(MansaAPIError, "not configured"):
            MansaMarketClient(token="").markets()

    def test_reiz_zmw_is_flagged_not_converted(self):
        rows = reconcile_quotes(
            [{"ticker": "REIZ", "price": "0.11", "currency": "ZMW", "exchange": "LUSE", "as_of": "2026-12-09"}],
            [{"ticker": "REIZ", "price": "0.11", "currency": "USD", "date": "2026-12-09"}],
        )
        self.assertIn("REIZ_CURRENCY_CONFLICT_REQUIRES_SOURCE_REVIEW", rows[0]["flags"])
        self.assertIn("CURRENCY_MISMATCH", rows[0]["flags"])
        self.assertFalse(rows[0]["approved_for_calculation"])

    def test_price_volume_mismatch_is_visible(self):
        rows = reconcile_quotes(
            [{"ticker": "PUMA", "price": "3.2", "volume": 100, "currency": "ZMW", "exchange": "LUSE", "as_of": "2026-12-09"}],
            [{"ticker": "PUMA", "price": "3.1", "volume": 90, "currency": "ZMW", "date": "2026-12-09"}],
        )
        self.assertEqual(rows[0]["status"], "REVIEW_REQUIRED")
        self.assertIn("PRICE_MISMATCH", rows[0]["flags"])
        self.assertIn("VOLUME_MISMATCH", rows[0]["flags"])

    def test_inputs_are_not_mutated_and_no_auto_approval(self):
        mansa = [{"ticker": "ATEL", "price": "1", "currency": "ZMW", "as_of": "2026-12-09"}]
        local = [{"ticker": "ATEL", "price": "1", "currency": "ZMW", "date": "2026-12-09"}]
        original_mansa, original_local = [dict(mansa[0])], [dict(local[0])]
        result = reconcile_quotes(mansa, local)
        self.assertEqual(mansa, original_mansa)
        self.assertEqual(local, original_local)
        self.assertFalse(result[0]["approved_for_calculation"])


if __name__ == "__main__":
    unittest.main()
