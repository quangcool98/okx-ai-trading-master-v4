"""Realized-only equity history derived from audited PAPER ledger events.

This deliberately excludes unrealized PnL and open-position mark-to-market.
"""
from __future__ import annotations

import math
from typing import Any


def build_realized_equity_curve(initial_equity: float, events: list[dict[str, Any]]) -> dict[str, Any]:
    if isinstance(initial_equity, bool) or not isinstance(initial_equity, (int, float)) or not math.isfinite(initial_equity) or initial_equity < 0:
        raise ValueError("initial_equity must be finite and non-negative")

    ordered = sorted(events, key=lambda event: (event.get("occurred_at", ""), event.get("event_id", "")))
    points: list[dict[str, Any]] = []
    realized = 0.0
    initialized_at = next((e["occurred_at"] for e in ordered if e.get("event_type") == "ledger_initialized"), None)
    if initialized_at is not None:
        points.append({
            "timestamp": initialized_at,
            "equity": float(initial_equity),
            "realized_net_pnl": 0.0,
            "event": "ledger_initialized",
        })

    for event in ordered:
        if event.get("event_type") != "paper_exit":
            continue
        payload = event.get("payload") or {}
        net_pnl = payload.get("net_pnl")
        if isinstance(net_pnl, bool) or not isinstance(net_pnl, (int, float)) or not math.isfinite(net_pnl):
            raise ValueError("paper_exit event has invalid net_pnl")
        realized += float(net_pnl)
        points.append({
            "timestamp": event["occurred_at"],
            "equity": float(initial_equity) + realized,
            "realized_net_pnl": realized,
            "event": "paper_exit",
            "position_id": payload.get("position_id"),
            "instrument": payload.get("instrument"),
        })

    return {
        "mode": "paper",
        "series_type": "realized_only",
        "includes_unrealized_pnl": False,
        "initial_equity": float(initial_equity),
        "realized_net_pnl": realized,
        "current_realized_equity": float(initial_equity) + realized,
        "point_count": len(points),
        "points": points,
        "source": "local_paper_ledger_events",
        "provenance": "Derived from ledger_initialized and paper_exit events; no market-price interpolation.",
    }
