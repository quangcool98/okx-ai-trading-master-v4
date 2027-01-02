import tempfile
import unittest
from datetime import datetime, timedelta, timezone
from pathlib import Path
from unittest.mock import patch

from fastapi import HTTPException

from okx_ai import api
from okx_ai.paper_ledger import LedgerError, PaperLedger


class PaperLedgerTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.path = Path(self.tmp.name) / "paper.sqlite3"
        self.ledger = PaperLedger(self.path, 100.0)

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
        for bad in (0, float("nan"), float("inf")):
            with self.assertRaises(LedgerError):
                self.ledger.open_position("BTC-USDT-SWAP", "long", bad, 100)
        pos = self.ledger.open_position("BTC-USDT-SWAP", "long", 1, 100, 0)
        self.ledger.close_position(pos.position_id, 101, 0)
        with self.assertRaises(LedgerError):
            self.ledger.close_position(pos.position_id, 102, 0)

    def test_event_audit_and_open_position_survive_reopen(self):
        pos = self.ledger.open_position("BTC-USDT-SWAP", "long", 0.1, 100, 0)
        reopened = PaperLedger(self.path, 999)
        snap = reopened.snapshot()
        self.assertEqual(snap["initial_equity"], 100)
        self.assertEqual(snap["event_count"], 2)
        self.assertEqual(snap["open_positions"][0]["position_id"], pos.position_id)
        self.assertEqual([e["event_type"] for e in reopened.events(10)],
                         ["paper_entry", "ledger_initialized"])

    def test_future_event_payload_does_not_corrupt_historical_risk_view(self):
        future = (datetime.now(timezone.utc) + timedelta(days=1)).isoformat()
        with self.ledger._db() as db:
            db.execute(
                "INSERT INTO ledger_events VALUES (?,?,?,?)",
                ("future-malformed", "paper_entry", future, "{not-json"),
            )
        context = self.ledger.risk_context(as_of=datetime.now(timezone.utc))
        self.assertEqual(context["open_positions"], 0)
        self.assertEqual(context["realized_net_pnl"], 0.0)

    def test_contract_metadata_migration_and_persistence(self):
        pos = self.ledger.open_position("BTC-USDT-SWAP", "long", 2, 50000, 0)
        # Legacy quantity is not silently inferred to be contracts.
        self.assertEqual(self.ledger.contract_positions(), [])
        attached = self.ledger.attach_contract_metadata(
            pos.position_id, instrument_id="BTC-USDT-SWAP", quantity_unit="contracts",
            instrument_type="SWAP", contract_type="linear",
            contract_value=0.01, contract_multiplier=1,
            settlement_currency="USDT", metadata_fetched_at_ms=1800000000000,
        )
        self.assertEqual(attached["quantity_unit"], "contracts")
        reopened = PaperLedger(self.path, 999)
        rows = reopened.contract_positions()
        self.assertEqual(len(rows), 1)
        self.assertEqual(rows[0]["position_id"], pos.position_id)
        self.assertEqual(rows[0]["contract_type"], "linear")
        self.assertEqual(rows[0]["metadata_source"], "okx_public_rest")

    def test_contract_position_close_fails_closed_without_mutating_ledger(self):
        pos = self.ledger.open_position("BTC-USDT-SWAP", "long", 2, 50000, 0)
        self.ledger.attach_contract_metadata(
            pos.position_id, instrument_id="BTC-USDT-SWAP", quantity_unit="contracts",
            instrument_type="SWAP", contract_type="linear",
            contract_value=0.01, contract_multiplier=1,
            settlement_currency="USDT", metadata_fetched_at_ms=1800000000000,
        )
        before_events = len(self.ledger.events(100))
        with self.assertRaisesRegex(LedgerError, "contract-aware"):
            self.ledger.close_position(pos.position_id, 51000, 0)
        snapshot = self.ledger.snapshot()
        self.assertEqual(snapshot["open_positions"][0]["status"], "open")
        self.assertEqual(len(self.ledger.events(100)), before_events)

    def test_contract_metadata_requires_explicit_matching_instrument_and_unit(self):
        pos = self.ledger.open_position("BTC-USDT-SWAP", "long", 2, 50000, 0)
        common = dict(
            instrument_type="SWAP", contract_type="linear",
            contract_value=0.01, contract_multiplier=1,
            settlement_currency="USDT", metadata_fetched_at_ms=1800000000000,
        )
        with self.assertRaisesRegex(LedgerError, "quantity_unit"):
            self.ledger.attach_contract_metadata(
                pos.position_id, instrument_id="BTC-USDT-SWAP",
                quantity_unit="base_asset", **common,
            )
        with self.assertRaisesRegex(LedgerError, "instrument_id"):
            self.ledger.attach_contract_metadata(
                pos.position_id, instrument_id="ETH-USDT-SWAP",
                quantity_unit="contracts", **common,
            )
        self.assertEqual(self.ledger.contract_positions(), [])

    def test_contract_metadata_rejects_invalid_or_closed_positions(self):
        pos = self.ledger.open_position("BTC-USDT-SWAP", "long", 2, 50000, 0)
        with self.assertRaises(LedgerError):
            self.ledger.attach_contract_metadata(
                pos.position_id, instrument_id="BTC-USDT-SWAP", quantity_unit="contracts",
                instrument_type="SWAP", contract_type="unknown",
                contract_value=0.01, contract_multiplier=1,
                settlement_currency="USDT", metadata_fetched_at_ms=1800000000000,
            )
        closed = self.ledger.close_position(pos.position_id, 50100, 0)
        with self.assertRaises(LedgerError):
            self.ledger.attach_contract_metadata(
                pos.position_id, instrument_id="BTC-USDT-SWAP", quantity_unit="contracts",
            instrument_type="SWAP", contract_type="linear",
                contract_value=0.01, contract_multiplier=1,
                settlement_currency="USDT", metadata_fetched_at_ms=1800000000000,
            )

    def test_rejects_invalid_initial_equity(self):
        for bad in (-1, float("nan"), float("inf")):
            with self.assertRaises(LedgerError):
                PaperLedger(Path(self.tmp.name) / "bad.sqlite3", bad)

    def test_events_limit_validation(self):
        for bad in (0, 1001, True):
            with self.assertRaises(LedgerError):
                self.ledger.events(bad)


class PaperReadAPItests(unittest.TestCase):
    def test_snapshot_endpoint_is_read_only_and_marks_paper_source(self):
        ledger = PaperLedger(Path(tempfile.mkdtemp()) / "api.sqlite3", 25)
        with patch.object(api, "get_paper_ledger", return_value=ledger):
            result = api.paper_ledger_snapshot()
        self.assertEqual(result["mode"], "paper")
        self.assertEqual(result["initial_equity"], 25)
        self.assertEqual(result["source"], "local_paper_ledger")

    def test_event_endpoint_returns_auditable_events(self):
        ledger = PaperLedger(Path(tempfile.mkdtemp()) / "events.sqlite3", 25)
        with patch.object(api, "get_paper_ledger", return_value=ledger):
            result = api.paper_ledger_events(10)
        self.assertEqual(result["mode"], "paper")
        self.assertEqual(result["count"], 1)
        self.assertEqual(result["events"][0]["event_type"], "ledger_initialized")

    def test_invalid_event_limit_maps_to_http_400(self):
        ledger = PaperLedger(Path(tempfile.mkdtemp()) / "badlimit.sqlite3", 25)
        with patch.object(api, "get_paper_ledger", return_value=ledger):
            with self.assertRaises(HTTPException) as caught:
                api.paper_ledger_events(1001)
        self.assertEqual(caught.exception.status_code, 400)

    def test_openapi_has_no_write_or_live_order_routes(self):
        paths = set(api.app.openapi()["paths"])
        self.assertIn("/api/paper/ledger", paths)
        self.assertIn("/api/paper/events", paths)
        self.assertFalse(any("place-order" in path or "execute" in path for path in paths))


if __name__ == "__main__":
    unittest.main()
