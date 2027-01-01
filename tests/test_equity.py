import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from okx_ai import api
from okx_ai.equity import build_realized_equity_curve
from okx_ai.paper_ledger import PaperLedger


class RealizedEquityCurveTests(unittest.TestCase):
    def test_curve_uses_only_realized_exit_events_in_time_order(self):
        events = [
            {"event_id": "b", "event_type": "paper_exit", "occurred_at": "2027-01-02T02:00:00+00:00",
             "payload": {"net_pnl": -2.0, "position_id": "p2", "instrument": "ETH-USDT-SWAP"}},
            {"event_id": "a", "event_type": "ledger_initialized", "occurred_at": "2027-01-02T00:00:00+00:00",
             "payload": {"initial_equity": 100}},
            {"event_id": "c", "event_type": "paper_exit", "occurred_at": "2027-01-02T01:00:00+00:00",
             "payload": {"net_pnl": 5.0, "position_id": "p1", "instrument": "BTC-USDT-SWAP"}},
        ]
        result = build_realized_equity_curve(100, events)
        self.assertEqual([p["equity"] for p in result["points"]], [100, 105, 103])
        self.assertEqual(result["series_type"], "realized_only")
        self.assertFalse(result["includes_unrealized_pnl"])
        self.assertEqual(result["realized_net_pnl"], 3)

    def test_invalid_exit_pnl_is_rejected(self):
        events = [{"event_id": "x", "event_type": "paper_exit", "occurred_at": "2027-01-02T00:00:00Z",
                   "payload": {"net_pnl": float("nan")}}]
        with self.assertRaises(ValueError):
            build_realized_equity_curve(100, events)

    def test_api_marks_curve_complete_for_full_event_history(self):
        ledger = PaperLedger(Path(tempfile.mkdtemp()) / "equity.sqlite3", 100)
        position = ledger.open_position("BTC-USDT-SWAP", "long", 0.01, 50000, 0)
        ledger.close_position(position.position_id, 50100, 0)
        with patch.object(api, "get_paper_ledger", return_value=ledger):
            result = api.paper_equity_curve()
        self.assertTrue(result["complete"])
        self.assertEqual(result["series_type"], "realized_only")
        self.assertAlmostEqual(result["current_realized_equity"], 101)
        self.assertEqual(result["point_count"], 2)

    def test_openapi_exposes_read_only_equity_route(self):
        paths = set(api.app.openapi()["paths"])
        self.assertIn("/api/paper/equity", paths)
        self.assertFalse(any("place-order" in path or "execute" in path for path in paths))


if __name__ == "__main__":
    unittest.main()
