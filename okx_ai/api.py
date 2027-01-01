"""Read-only FastAPI facade over the public OKX market-data adapter.

No credentials, private endpoints, account access, or order routes exist here.
"""
from __future__ import annotations

from dataclasses import asdict
from typing import Any

from fastapi import FastAPI, HTTPException, Query, WebSocket

from .okx_public import OKXPublicError, OKXPublicREST

app = FastAPI(
    title="OKX AI Trading Master V4 — Public Data API",
    version="0.1.0",
    description="Read-only public market data. PAPER execution is not exposed by this API.",
)
client = OKXPublicREST()


def _call(operation):
    try:
        return operation()
    except OKXPublicError as exc:
        raise HTTPException(status_code=502, detail=str(exc)) from exc
    except (ValueError, TypeError) as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc


@app.get("/health")
def health() -> dict[str, str]:
    return {"status": "ok", "mode": "public-data-only", "execution": "disabled"}


@app.get("/api/markets")
def markets(inst_type: str = Query(default="SWAP", pattern="^(SWAP|SPOT|FUTURES|OPTION)$")) -> dict[str, Any]:
    rows = _call(lambda: client.get_tickers(inst_type))
    return {"source": "okx_public_rest", "count": len(rows), "markets": [asdict(row) | {"spread_fraction": row.spread_fraction} for row in rows]}


@app.get("/api/orderbook/{inst_id}")
def orderbook(inst_id: str, depth: int = Query(default=20, ge=1, le=400)) -> dict[str, Any]:
    row = _call(lambda: client.get_order_book(inst_id, depth))
    return {"source": row.source, **asdict(row)}


@app.get("/api/candles/{inst_id}")
def candles(
    inst_id: str,
    bar: str = Query(default="5m", min_length=1, max_length=10),
    limit: int = Query(default=100, ge=1, le=300),
) -> dict[str, Any]:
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
            await websocket.send_json({"source":"okx_public_websocket","status":"upstream_error","detail":str(exc)})
        finally:
            await websocket.close(code=1011)
