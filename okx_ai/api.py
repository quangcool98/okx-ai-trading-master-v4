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
from .risk import RiskMetrics, assess_paper_risk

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


@app.get("/api/paper/ledger")
def paper_ledger_snapshot() -> dict[str, Any]:
    return _call(lambda: get_paper_ledger().snapshot())


@app.get("/api/paper/risk")
def paper_risk_status(proposed_risk_amount: float = Query(default=0.0, ge=0.0)) -> dict[str, Any]:
    """Read-only risk preview. Missing trusted baselines intentionally block approval."""
    snapshot = _call(lambda: get_paper_ledger().snapshot())
    equity = snapshot["equity_before_unrealized"]
    if equity <= 0:
        return {
            "mode": "paper", "decision": "blocked", "reason": "positive_equity_baseline_unavailable",
            "entry_approval": False, "execution": "disabled",
            "checks": [{"name": "equity", "status": "unavailable",
                        "reason": "configure_positive_paper_initial_equity"}],
        }
    metrics = RiskMetrics(
        equity=equity,
        peak_equity=None,
        realized_day_pnl=None,
        open_positions=len(snapshot["open_positions"]),
        proposed_risk_amount=proposed_risk_amount,
    )
    return _call(lambda: assess_paper_risk(metrics))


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
