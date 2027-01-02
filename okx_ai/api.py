"""Read-only FastAPI facade over public OKX data and the local PAPER ledger.

No credentials, private exchange endpoints, account access, or order routes exist.
"""
from __future__ import annotations

import os
from dataclasses import asdict
from functools import lru_cache
from typing import Any

from fastapi import FastAPI, HTTPException, Query, WebSocket

from .okx_public import OKXPublicError, OKXPublicREST
from .paper_ledger import LedgerError, PaperLedger
from .equity import build_realized_equity_curve
from .contract_valuation import value_derivative_position
from .risk import RiskMetrics, assess_paper_risk
import time

app = FastAPI(
    title="OKX AI Trading Master V4 — Read-only API",
    version="0.2.0",
    description="Public OKX market data and read-only local PAPER ledger. No order execution routes.",
)
client = OKXPublicREST()


@lru_cache(maxsize=1)
def get_paper_ledger() -> PaperLedger:
    path = os.getenv("PAPER_DB_PATH", "/tmp/okx-v4-paper.sqlite3")
    equity = os.getenv("PAPER_INITIAL_EQUITY", "0")
    return PaperLedger(path, float(equity))


def _call(operation):
    try:
        return operation()
    except OKXPublicError as exc:
        raise HTTPException(status_code=502, detail=str(exc)) from exc
    except (ValueError, TypeError, LedgerError) as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc


@app.get("/health")
def health() -> dict[str, str]:
    return {"status": "ok", "mode": "paper", "market_data": "public_only", "live_execution": "disabled"}


@app.get("/api/markets")
def markets(inst_type: str = Query(default="SWAP", pattern="^(SWAP|SPOT|FUTURES|OPTION)$")) -> dict[str, Any]:
    rows = _call(lambda: client.get_tickers(inst_type))
    return {"source": "okx_public_rest", "count": len(rows), "markets": [asdict(row) | {"spread_fraction": row.spread_fraction} for row in rows]}


@app.get("/api/instruments/{inst_type}")
def instruments(inst_type: str) -> dict[str, Any]:
    """Public exchange instrument metadata for display and PAPER validation only."""
    rows = _call(lambda: client.get_instruments(inst_type.upper()))
    return {"source": "okx_public_rest", "count": len(rows), "instruments": [asdict(row) for row in rows]}


@app.get("/api/orderbook/{inst_id}")
def orderbook(inst_id: str, depth: int = Query(default=20, ge=1, le=400)) -> dict[str, Any]:
    row = _call(lambda: client.get_order_book(inst_id, depth))
    return {"source": row.source, **asdict(row)}


@app.get("/api/candles/{inst_id}")
def candles(inst_id: str, bar: str = Query(default="5m", min_length=1, max_length=10),
            limit: int = Query(default=100, ge=1, le=300)) -> dict[str, Any]:
    rows = _call(lambda: client.get_candles(inst_id, bar, limit))
    return {"source": "okx_public_rest", "instrument_id": inst_id, "bar": bar,
            "count": len(rows), "candles": [asdict(row) for row in rows]}


@app.get("/api/trades/{inst_id}")
def trades(inst_id: str, limit: int = Query(default=100, ge=1, le=500)) -> dict[str, Any]:
    rows = _call(lambda: client.get_recent_trades(inst_id, limit))
    return {"source": "okx_public_rest", "instrument_id": inst_id, "count": len(rows), "trades": rows}


@app.get("/api/funding/{inst_id}")
def funding(inst_id: str) -> dict[str, Any]:
    return _call(lambda: client.get_funding_rate(inst_id))


@app.get("/api/paper/valuation/{inst_type}/{inst_id}")
def paper_position_valuation(
    inst_type: str,
    inst_id: str,
    side: str = Query(..., pattern="^(long|short)$"),
    contracts: float = Query(..., gt=0),
    entry_price: float = Query(..., gt=0),
    max_age_ms: int = Query(default=30000, ge=1000, le=120000),
) -> dict[str, Any]:
    """Read-only mark-to-market preview for a caller-described PAPER position."""
    normalized_type = inst_type.upper()
    if normalized_type not in {"SWAP", "FUTURES"}:
        raise HTTPException(status_code=400, detail="only SWAP and FUTURES are supported")
    instruments = _call(lambda: client.get_instruments(normalized_type))
    instrument = next((item for item in instruments if item.instrument_id == inst_id), None)
    if instrument is None:
        raise HTTPException(status_code=404, detail="instrument metadata not found")
    mark = _call(lambda: client.get_mark_price(normalized_type, inst_id))
    now_ms = int(time.time() * 1000)
    valuation = _call(lambda: value_derivative_position(
        instrument=instrument, side=side, contracts=contracts,
        entry_price=entry_price, mark_price=mark.mark_price,
        mark_timestamp_ms=mark.timestamp_ms, now_ms=now_ms,
        max_age_ms=max_age_ms,
    ))
    return {"mode": "paper_preview", "execution": "disabled",
            "position_source": "caller_supplied_query",
            "position_persisted": False, "portfolio_included": False,
            "instrument": asdict(instrument), "market_mark": asdict(mark),
            "valuation": valuation}


@app.get("/api/paper/ledger")
def paper_ledger_snapshot() -> dict[str, Any]:
    return _call(lambda: get_paper_ledger().snapshot())


@app.get("/api/paper/risk")
def paper_risk_status(proposed_risk_amount: float = Query(default=0.0, ge=0.0)) -> dict[str, Any]:
    """Read-only risk preview using complete, persisted UTC realized-PnL history."""
    ledger = get_paper_ledger()
    context = _call(lambda: ledger.risk_context())
    equity = context["realized_equity"]
    if equity <= 0:
        return {
            "mode": "paper", "decision": "blocked", "reason": "positive_equity_baseline_unavailable",
            "entry_approval": False, "execution": "disabled", "risk_context": context,
            "checks": [{"name": "equity", "status": "unavailable",
                        "reason": "configure_positive_paper_initial_equity"}],
        }
    metrics = RiskMetrics(
        equity=equity,
        peak_equity=context["realized_equity_high_water_mark"],
        realized_day_pnl=context["realized_day_pnl"],
        open_positions=context["open_positions"],
        proposed_risk_amount=proposed_risk_amount,
    )
    result = _call(lambda: assess_paper_risk(metrics))
    return result | {"risk_context": context, "execution": "disabled"}


@app.get("/api/paper/equity")
def paper_equity_curve() -> dict[str, Any]:
    """Return a realized-only curve; open-position mark-to-market is intentionally absent."""
    ledger = get_paper_ledger()
    snapshot = _call(lambda: ledger.snapshot())
    events = _call(lambda: ledger.events(1000))
    curve = _call(lambda: build_realized_equity_curve(
        snapshot["initial_equity"], events
    ))
    complete = snapshot["event_count"] <= len(events)
    return curve | {
        "complete": complete,
        "event_count": snapshot["event_count"],
        "events_returned": len(events),
        "warning": None if complete else "event_history_truncated_at_1000",
    }


@app.get("/api/paper/events")
def paper_ledger_events(limit: int = Query(default=100, ge=1, le=1000)) -> dict[str, Any]:
    events = _call(lambda: get_paper_ledger().events(limit))
    return {"mode": "paper", "source": "local_paper_ledger", "count": len(events), "events": events}


@app.websocket("/ws/market/{inst_id}")
async def market_stream(websocket: WebSocket, inst_id: str, channels: str = "tickers,trades,books5") -> None:
    """Browser-facing relay for public OKX streams only."""
    from .okx_ws import stream_public
    await websocket.accept()
    selected = tuple(part.strip() for part in channels.split(",") if part.strip())
    try:
        async for event in stream_public(inst_id, selected):
            await websocket.send_json(event)
    except Exception as exc:
        try:
            await websocket.send_json({"source": "okx_public_websocket", "status": "upstream_error", "detail": str(exc)})
        finally:
            await websocket.close(code=1011)
