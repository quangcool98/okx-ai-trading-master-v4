import tempfile
import unittest
from pathlib import Path

from okx_ai.paper_ledger import LedgerError, PaperLedger


class PaperLedgerTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.ledger = PaperLedger(Path(self.tmp.name) / "paper.sqlite3", 100.0)

    def tearDown(self):
        self.tmp.cleanup()

    def test_long_close_accounts_for_both_fees_and_persists(self):
        pos = self.ledger.open_position("BTC-USDT-SWAP", "long", 0.01, 50000, 0.001)
        result = self.ledger.close_position(pos.position_id, 51000, 0.001)
        self.assertAlmostEqual(result["gross_pnl"], 10.0)
        self.assertAlmostEqual(result["entry_fee"], 0.5)
        self.assertAlmostEqual(result["exit_fee"], 0.51)
        self.assertAlmostEqual(result["net_pnl"], 8.99)
        snap = self.ledger.snapshot()
        self.assertEqual(snap["mode"], "paper")
        self.assertAlmostEqual(snap["realized_net_pnl"], 8.99)
        self.assertEqual(snap["open_positions"], [])

    def test_short_pnl_direction(self):
        pos = self.ledger.open_position("ETH-USDT-SWAP", "short", 1, 2000, 0)
        result = self.ledger.close_position(pos.position_id, 1900, 0)
        self.assertEqual(result["net_pnl"], 100)

    def test_rejects_invalid_values_and_double_close(self):
        with self.assertRaises(LedgerError):
            self.ledger.open_position("BTC-USDT-SWAP", "long", 0, 100)
        pos = self.ledger.open_position("BTC-USDT-SWAP", "long", 1, 100, 0)
        self.ledger.close_position(pos.position_id, 101, 0)
        with self.assertRaises(LedgerError):
            self.ledger.close_position(pos.position_id, 102, 0)

    def test_event_audit_and_open_position_survive_reopen(self):
        pos = self.ledger.open_position("BTC-USDT-SWAP", "long", 0.1, 100, 0)
        reopened = PaperLedger(Path(self.tmp.name) / "paper.sqlite3", 999)
        snap = reopened.snapshot()
        self.assertEqual(snap["initial_equity"], 100)
        self.assertEqual(snap["event_count"], 2)
        self.assertEqual(snap["open_positions"][0]["position_id"], pos.position_id)

    def test_rejects_invalid_initial_equity(self):
        with self.assertRaises(LedgerError):
            PaperLedger(Path(self.tmp.name) / "bad.sqlite3", -1)


if __name__ == "__main__":
    unittest.main()
