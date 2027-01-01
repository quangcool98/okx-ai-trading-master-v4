import tempfile
import unittest
from datetime import datetime, timezone
from pathlib import Path

from okx_ai.paper_ledger import LedgerError, PaperLedger


class PaperRiskContextTests(unittest.TestCase):
    def setUp(self):
        self.path = Path(tempfile.mkdtemp()) / "risk-context.sqlite3"
        self.ledger = PaperLedger(self.path, 100.0)

    def test_daily_pnl_and_high_water_mark_derive_from_all_exit_events(self):
        first = self.ledger.open_position("BTC-USDT-SWAP", "long", 1, 10, 0)
        self.ledger.close_position(first.position_id, 15, 0)
        second = self.ledger.open_position("ETH-USDT-SWAP", "long", 1, 10, 0)
        self.ledger.close_position(second.position_id, 8, 0)

        context = self.ledger.risk_context()
        self.assertEqual(context["realized_day_pnl"], 3.0)
        self.assertEqual(context["realized_net_pnl"], 3.0)
        self.assertEqual(context["realized_equity"], 103.0)
        self.assertEqual(context["realized_equity_high_water_mark"], 105.0)
        self.assertTrue(context["complete"])
        self.assertEqual(context["timezone"], "UTC")

    def test_context_survives_ledger_reopen(self):
        position = self.ledger.open_position("BTC-USDT-SWAP", "long", 1, 10, 0)
        self.ledger.close_position(position.position_id, 12, 0)
        reopened = PaperLedger(self.path, 999.0)
        context = reopened.risk_context()
        self.assertEqual(context["initial_equity"], 100.0)
        self.assertEqual(context["realized_equity"], 102.0)
        self.assertEqual(context["realized_equity_high_water_mark"], 102.0)

    def test_naive_as_of_timestamp_is_rejected(self):
        with self.assertRaises(LedgerError):
            self.ledger.risk_context(datetime(2027, 1, 2, 12, 0))

    def test_as_of_excludes_later_exit_events_from_all_aggregates(self):
        position = self.ledger.open_position("BTC-USDT-SWAP", "long", 1, 10, 0)
        self.ledger.close_position(position.position_id, 15, 0)
        with self.ledger._db() as db:
            db.execute(
                "UPDATE ledger_events SET occurred_at=? WHERE event_type='paper_exit'",
                ("2027-01-03T00:00:00+00:00",),
            )
        context = self.ledger.risk_context(datetime(2027, 1, 2, 23, 59, tzinfo=timezone.utc))
        self.assertEqual(context["realized_net_pnl"], 0.0)
        self.assertEqual(context["realized_day_pnl"], 0.0)
        self.assertEqual(context["realized_equity"], 100.0)
        self.assertEqual(context["realized_equity_high_water_mark"], 100.0)
        # The position was open at the historical cutoff because its exit was later.
        self.assertEqual(context["open_positions"], 1)

    def test_as_of_excludes_later_entry_from_open_position_count(self):
        self.ledger.open_position("BTC-USDT-SWAP", "long", 1, 10, 0)
        with self.ledger._db() as db:
            db.execute(
                "UPDATE ledger_events SET occurred_at=? WHERE event_type='paper_entry'",
                ("2027-01-03T00:00:00+00:00",),
            )
        context = self.ledger.risk_context(
            datetime(2027, 1, 2, 23, 59, tzinfo=timezone.utc)
        )
        self.assertEqual(context["open_positions"], 0)


if __name__ == "__main__":
    unittest.main()
