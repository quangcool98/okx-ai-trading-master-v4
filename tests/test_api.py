import unittest
from unittest.mock import patch

from fastapi import HTTPException
from okx_ai import api
from okx_ai.okx_public import Instrument, MarkPrice, MarketTicker, OKXPublicError


class PublicAPIServiceTests(unittest.TestCase):
    def test_health_reports_paper_mode_and_live_execution_disabled(self):
        self.assertEqual(api.health(), {
            "status": "ok", "mode": "paper", "market_data": "public_only",
            "live_execution": "disabled"
        })

    def test_markets_preserves_source_and_normalizes_spread(self):
        ticker = MarketTicker("BTC-USDT-SWAP", 100, 99, 101, 5000000, 1800000000000)
        with patch.object(api.client, "get_tickers", return_value=[ticker]):
            result = api.markets()
        self.assertEqual(result["source"], "okx_public_rest")
        self.assertEqual(result["count"], 1)
        self.assertAlmostEqual(result["markets"][0]["spread_fraction"], 0.02)

    def test_adapter_error_maps_to_502(self):
        with patch.object(api.client, "get_tickers", side_effect=OKXPublicError("upstream down")):
            with self.assertRaises(HTTPException) as caught:
                api.markets()
        self.assertEqual(caught.exception.status_code, 502)

    def test_invalid_orderbook_arguments_map_to_400(self):
        with patch.object(api.client, "get_order_book", side_effect=ValueError("bad depth")):
            with self.assertRaises(HTTPException) as caught:
                api.orderbook("BTC-USDT-SWAP", 20)
        self.assertEqual(caught.exception.status_code, 400)

    def test_paper_risk_preview_uses_persisted_baselines(self):
        with patch.object(api, "get_paper_ledger") as ledger:
            ledger.return_value.risk_context.return_value = {
                "realized_equity": 1000.0, "realized_equity_high_water_mark": 1010.0,
                "realized_day_pnl": -1.0, "open_positions": 0,
                "source": "local_paper_ledger", "complete": True,
            }
            result = api.paper_risk_status(proposed_risk_amount=1.0)
        self.assertEqual(result["decision"], "approved")
        self.assertTrue(result["entry_approval"])
        self.assertEqual(result["execution"], "disabled")
        self.assertTrue(result["risk_context"]["complete"])

    def test_contract_valuation_is_explicitly_preview_only(self):
        instrument = Instrument(
            "BTC-USDT-SWAP", "SWAP", "live", 0.1, 1.0, 1.0,
            0.01, 1.0, "BTC", "linear", "USDT", 1800000000000
        )
        mark = MarkPrice("BTC-USDT-SWAP", 61000.0, 1800000000000)
        with patch.object(api.client, "get_instruments", return_value=[instrument]), \
             patch.object(api.client, "get_mark_price", return_value=mark), \
             patch.object(api.time, "time", return_value=1800000000.1):
            result = api.paper_position_valuation(
                "SWAP", "BTC-USDT-SWAP", "long", 5.0, 60000.0, 30000
            )
        self.assertEqual(result["mode"], "paper_preview")
        self.assertEqual(result["position_source"], "caller_supplied_query")
        self.assertFalse(result["position_persisted"])
        self.assertFalse(result["portfolio_included"])
        self.assertEqual(result["execution"], "disabled")
        self.assertAlmostEqual(result["valuation"]["gross_unrealized_pnl"], 50.0)

    def test_openapi_has_no_trade_or_private_account_routes(self):
        paths = set(api.app.openapi()["paths"])
        self.assertIn("/api/markets", paths)
        self.assertIn("/api/orderbook/{inst_id}", paths)
        self.assertIn("/api/paper/ledger", paths)
        self.assertIn("/api/paper/events", paths)
        self.assertIn("/api/paper/risk", paths)
        self.assertFalse(any("place-order" in path or "account" in path for path in paths))


if __name__ == "__main__":
    unittest.main()
