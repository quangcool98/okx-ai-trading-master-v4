"""Auditable PAPER-only ledger backed by SQLite.

Prices and quantities are caller-supplied simulated fills. No exchange client,
credentials, private endpoints, or live-order path are present.
"""
from __future__ import annotations

import json
import math
import sqlite3
import uuid
from dataclasses import asdict, dataclass
from datetime import datetime, timezone
from pathlib import Path
from typing import Literal


class LedgerError(ValueError):
    pass


@dataclass(frozen=True)
class Position:
    position_id: str
    instrument: str
    side: Literal["long", "short"]
    quantity: float
    entry_price: float
    entry_fee: float
    opened_at: str


def _now() -> datetime:
    return datetime.now(timezone.utc)


def _iso(value: datetime) -> str:
    if value.tzinfo is None:
        raise LedgerError("as_of must be timezone-aware")
    return value.astimezone(timezone.utc).isoformat()


class PaperLedger:
    def __init__(self, db_path: str | Path, initial_equity: float) -> None:
        try:
            equity = float(initial_equity)
        except (TypeError, ValueError) as exc:
            raise LedgerError("initial_equity must be finite and non-negative") from exc
        if not math.isfinite(equity) or equity < 0:
            raise LedgerError("initial_equity must be finite and non-negative")
        self.db_path = str(db_path)
        Path(self.db_path).parent.mkdir(parents=True, exist_ok=True)
        with self._db() as db:
            db.executescript("""
                CREATE TABLE IF NOT EXISTS ledger_meta (
                    key TEXT PRIMARY KEY, value TEXT NOT NULL
                );
                CREATE TABLE IF NOT EXISTS positions (
                    position_id TEXT PRIMARY KEY, instrument TEXT NOT NULL,
                    side TEXT NOT NULL CHECK(side IN ('long','short')),
                    quantity REAL NOT NULL, entry_price REAL NOT NULL,
                    entry_fee REAL NOT NULL, opened_at TEXT NOT NULL,
                    status TEXT NOT NULL CHECK(status IN ('open','closed')),
                    quantity_unit TEXT,
                    instrument_type TEXT,
                    contract_type TEXT,
                    contract_value REAL,
                    contract_multiplier REAL,
                    settlement_currency TEXT,
                    metadata_source TEXT,
                    metadata_fetched_at_ms INTEGER
                );
                CREATE TABLE IF NOT EXISTS ledger_events (
                    event_id TEXT PRIMARY KEY, event_type TEXT NOT NULL,
                    occurred_at TEXT NOT NULL, payload TEXT NOT NULL
                );
            """)
            # Backward-compatible additive migration. Legacy rows remain explicitly
            # unclassified; never infer whether their quantity means coins or contracts.
            existing_columns = {item["name"] for item in db.execute("PRAGMA table_info(positions)")}
            additions = {
                "quantity_unit": "TEXT",
                "instrument_type": "TEXT",
                "contract_type": "TEXT",
                "contract_value": "REAL",
                "contract_multiplier": "REAL",
                "settlement_currency": "TEXT",
                "metadata_source": "TEXT",
                "metadata_fetched_at_ms": "INTEGER",
            }
            for column, sql_type in additions.items():
                if column not in existing_columns:
                    db.execute(f"ALTER TABLE positions ADD COLUMN {column} {sql_type}")
            row = db.execute("SELECT value FROM ledger_meta WHERE key='initial_equity'").fetchone()
            if row is None:
                db.execute("INSERT INTO ledger_meta VALUES ('initial_equity', ?)", (str(equity),))
                self._event(db, "ledger_initialized", {"initial_equity": equity, "mode": "paper"})

    def _db(self) -> sqlite3.Connection:
        db = sqlite3.connect(self.db_path, timeout=10)
        db.row_factory = sqlite3.Row
        return db

    @staticmethod
    def _event(db: sqlite3.Connection, event_type: str, payload: dict) -> None:
        db.execute("INSERT INTO ledger_events VALUES (?,?,?,?)",
                   (uuid.uuid4().hex, event_type, _iso(_now()), json.dumps(payload, sort_keys=True)))

    @staticmethod
    def _positive(name: str, value: float) -> float:
        try:
            number = float(value)
        except (TypeError, ValueError) as exc:
            raise LedgerError(f"{name} must be numeric") from exc
        if not math.isfinite(number) or number <= 0:
            raise LedgerError(f"{name} must be finite and positive")
        return number

    def open_position(self, instrument: str, side: Literal["long", "short"],
                      quantity: float, entry_price: float, fee_rate: float = 0.0005) -> Position:
        if not instrument or side not in ("long", "short"):
            raise LedgerError("instrument and valid long/short side are required")
        qty, price = self._positive("quantity", quantity), self._positive("entry_price", entry_price)
        fee_rate = self._fee_rate(fee_rate)
        fee = qty * price * fee_rate
        position = Position(uuid.uuid4().hex, instrument, side, qty, price, fee, _iso(_now()))
        with self._db() as db:
            db.execute(
                """INSERT INTO positions
                   (position_id,instrument,side,quantity,entry_price,entry_fee,opened_at,status)
                   VALUES (?,?,?,?,?,?,?, 'open')""",
                (position.position_id, instrument, side, qty, price, fee, position.opened_at),
            )
            self._event(db, "paper_entry", asdict(position) | {"mode": "paper", "fill_model": "caller_supplied"})
        return position

    def attach_contract_metadata(
        self, position_id: str, *, instrument_id: str, quantity_unit: str,
        instrument_type: str, contract_type: str, contract_value: float,
        contract_multiplier: float, settlement_currency: str,
        metadata_fetched_at_ms: int, metadata_source: str = "okx_public_rest",
    ) -> dict:
        """Attach metadata only after explicit confirmation of contract units.

        Legacy quantity is ambiguous. Metadata lookup alone must never reinterpret
        it as contracts. The exact instrument and unit must be confirmed.
        This method does not calculate PnL or authorize execution.
        """
        if not isinstance(instrument_id, str) or not instrument_id or instrument_id != self._position_instrument(position_id):
            raise LedgerError("instrument_id must exactly match the persisted position instrument")
        if quantity_unit != "contracts":
            raise LedgerError("quantity_unit must be explicitly confirmed as contracts")
        if instrument_type not in {"SWAP", "FUTURES"}:
            raise LedgerError("instrument_type must be SWAP or FUTURES")
        if contract_type not in {"linear", "inverse"}:
            raise LedgerError("contract_type must be linear or inverse")
        value = self._positive("contract_value", contract_value)
        multiplier = self._positive("contract_multiplier", contract_multiplier)
        if not settlement_currency or not isinstance(settlement_currency, str):
            raise LedgerError("settlement_currency is required")
        if isinstance(metadata_fetched_at_ms, bool) or not isinstance(metadata_fetched_at_ms, int) or metadata_fetched_at_ms <= 0:
            raise LedgerError("metadata_fetched_at_ms must be a positive integer")
        if metadata_source != "okx_public_rest":
            raise LedgerError("metadata_source must be okx_public_rest")
        with self._db() as db:
            row = db.execute("SELECT status FROM positions WHERE position_id=?", (position_id,)).fetchone()
            if row is None or row["status"] != "open":
                raise LedgerError("open position not found")
            db.execute(
                """UPDATE positions SET quantity_unit=?, instrument_type=?,
                   contract_type=?, contract_value=?, contract_multiplier=?,
                   settlement_currency=?, metadata_source=?, metadata_fetched_at_ms=?
                   WHERE position_id=?""",
                (quantity_unit, instrument_type, contract_type, value, multiplier, settlement_currency,
                 metadata_source, metadata_fetched_at_ms, position_id),
            )
            payload = {"position_id": position_id, "instrument_id": instrument_id,
                       "quantity_unit": quantity_unit,
                       "instrument_type": instrument_type, "contract_type": contract_type,
                       "contract_value": value, "contract_multiplier": multiplier,
                       "settlement_currency": settlement_currency,
                       "metadata_source": metadata_source,
                       "metadata_fetched_at_ms": metadata_fetched_at_ms, "mode": "paper"}
            self._event(db, "paper_contract_metadata_attached", payload)
        return payload

    def _position_instrument(self, position_id: str) -> str | None:
        with self._db() as db:
            row = db.execute(
                "SELECT instrument FROM positions WHERE position_id=? AND status='open'",
                (position_id,),
            ).fetchone()
        return row["instrument"] if row else None

    def contract_positions(self) -> list[dict]:
        """Return only open positions with complete persisted contract metadata."""
        with self._db() as db:
            rows = db.execute(
                """SELECT * FROM positions WHERE status='open'
                   AND quantity_unit='contracts' AND instrument_type IS NOT NULL
                   AND contract_type IS NOT NULL AND contract_value IS NOT NULL
                   AND contract_multiplier IS NOT NULL AND settlement_currency IS NOT NULL
                   AND metadata_source='okx_public_rest'
                   AND metadata_fetched_at_ms IS NOT NULL ORDER BY opened_at"""
            ).fetchall()
        return [dict(row) for row in rows]

    @staticmethod
    def _fee_rate(fee_rate: float) -> float:
        try:
            rate = float(fee_rate)
        except (TypeError, ValueError) as exc:
            raise LedgerError("fee_rate must be finite and between 0 and 0.1") from exc
        if not math.isfinite(rate) or not 0 <= rate < 0.1:
            raise LedgerError("fee_rate must be finite and between 0 and 0.1")
        return rate

    def close_position(self, position_id: str, exit_price: float,
                       fee_rate: float = 0.0005) -> dict:
        price, fee_rate = self._positive("exit_price", exit_price), self._fee_rate(fee_rate)
        with self._db() as db:
            row = db.execute("SELECT * FROM positions WHERE position_id=?", (position_id,)).fetchone()
            if row is None or row["status"] != "open":
                raise LedgerError("open position not found")
            # Legacy close accounting assumes quantity is an underlying-asset
            # amount. Once a row is classified as contracts, that assumption is
            # unsafe: contract-aware entry fees and inverse/linear settlement
            # accounting are not yet persisted end-to-end. Fail closed rather
            # than silently book an incorrect realized PnL.
            if row["quantity_unit"] == "contracts":
                raise LedgerError(
                    "contract position close is blocked until contract-aware "
                    "entry fee and settlement accounting is implemented"
                )
            gross = (price - row["entry_price"]) * row["quantity"]
            if row["side"] == "short":
                gross = -gross
            exit_fee = row["quantity"] * price * fee_rate
            net = gross - row["entry_fee"] - exit_fee
            db.execute("UPDATE positions SET status='closed' WHERE position_id=?", (position_id,))
            result = {"position_id": position_id, "instrument": row["instrument"],
                      "side": row["side"], "quantity": row["quantity"],
                      "entry_price": row["entry_price"], "exit_price": price,
                      "gross_pnl": gross, "entry_fee": row["entry_fee"],
                      "exit_fee": exit_fee, "net_pnl": net, "mode": "paper",
                      "closed_at": _iso(_now())}
            self._event(db, "paper_exit", result)
            return result

    def events(self, limit: int = 100) -> list[dict]:
        if isinstance(limit, bool) or not isinstance(limit, int) or not 1 <= limit <= 1000:
            raise LedgerError("limit must be an integer from 1 to 1000")
        with self._db() as db:
            rows = db.execute(
                "SELECT event_id,event_type,occurred_at,payload FROM ledger_events "
                "ORDER BY occurred_at DESC,event_id DESC LIMIT ?", (limit,)
            ).fetchall()
        return [{"event_id": r["event_id"], "event_type": r["event_type"],
                 "occurred_at": r["occurred_at"], "payload": json.loads(r["payload"]),
                 "source": "local_paper_ledger"} for r in rows]

    def risk_context(self, as_of: datetime | None = None) -> dict:
        """Derive UTC daily realized PnL and realized-equity high-water mark from all ledger exits."""
        instant = as_of or _now()
        if instant.tzinfo is None:
            raise LedgerError("as_of must be timezone-aware")
        instant = instant.astimezone(timezone.utc)
        with self._db() as db:
            initial_row = db.execute(
                "SELECT value FROM ledger_meta WHERE key='initial_equity'"
            ).fetchone()
            if initial_row is None:
                raise LedgerError("initial equity baseline missing")
            initial = float(initial_row["value"])
            rows = db.execute(
                "SELECT event_id,event_type,occurred_at,payload FROM ledger_events "
                "WHERE event_type IN ('paper_entry','paper_exit') "
                "ORDER BY occurred_at,event_id"
            ).fetchall()

        realized_total = 0.0
        daily_realized = 0.0
        high_water = initial
        active_positions: set[str] = set()
        for row in rows:
            try:
                occurred = datetime.fromisoformat(row["occurred_at"].replace("Z", "+00:00"))
                if occurred.tzinfo is None:
                    raise ValueError("naive timestamp")
                occurred = occurred.astimezone(timezone.utc)
            except (ValueError, TypeError) as exc:
                raise LedgerError(f"invalid PAPER event timestamp {row['event_id']}") from exc
            # Future events are outside this historical view. Do not let their
            # payload shape affect an earlier as_of query.
            if occurred > instant:
                continue
            try:
                payload = json.loads(row["payload"])
                position_id = payload["position_id"]
                if not isinstance(position_id, str) or not position_id:
                    raise ValueError("invalid position_id")
                pnl = None
                if row["event_type"] == "paper_exit":
                    pnl = payload["net_pnl"]
                    if isinstance(pnl, bool) or not isinstance(pnl, (int, float)) or not math.isfinite(pnl):
                        raise ValueError("invalid net_pnl")
            except (ValueError, TypeError, KeyError, json.JSONDecodeError) as exc:
                raise LedgerError(f"invalid PAPER event {row['event_id']}") from exc
            if row["event_type"] == "paper_entry":
                active_positions.add(position_id)
                continue
            active_positions.discard(position_id)
            realized_total += float(pnl)
            high_water = max(high_water, initial + realized_total)
            if occurred.date() == instant.date():
                daily_realized += float(pnl)
        open_count = len(active_positions)

        return {
            "mode": "paper",
            "as_of": instant.isoformat(),
            "timezone": "UTC",
            "initial_equity": initial,
            "realized_net_pnl": realized_total,
            "realized_day_pnl": daily_realized,
            "realized_equity": initial + realized_total,
            "realized_equity_high_water_mark": high_water,
            "open_positions": int(open_count),
            "source": "local_paper_ledger",
            "provenance": "All persisted paper_exit events; daily bucket is UTC; excludes unrealized PnL.",
            "complete": True,
        }

    def snapshot(self) -> dict:
        with self._db() as db:
            initial = float(db.execute("SELECT value FROM ledger_meta WHERE key='initial_equity'").fetchone()["value"])
            open_rows = db.execute("SELECT * FROM positions WHERE status='open' ORDER BY opened_at").fetchall()
            events = db.execute("SELECT event_type,payload FROM ledger_events").fetchall()
            closed = [json.loads(r["payload"]) for r in events if r["event_type"] == "paper_exit"]
            realized = sum(x["net_pnl"] for x in closed)
            entry_fees_open = sum(r["entry_fee"] for r in open_rows)
            return {"mode": "paper", "initial_equity": initial,
                    "realized_net_pnl": realized, "equity_before_unrealized": initial + realized,
                    "open_positions": [dict(r) for r in open_rows],
                    "open_entry_fees": entry_fees_open,
                    "event_count": len(events), "source": "local_paper_ledger"}
