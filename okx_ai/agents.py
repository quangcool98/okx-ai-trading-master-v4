"""Small deterministic agents; no network calls and no order execution.

Only caller-supplied observations are analyzed. Missing fields stay unknown;
this module never fabricates on-chain, order-book, or exchange observations.
"""
from __future__ import annotations

from dataclasses import dataclass, asdict
from math import isfinite
from time import time
from typing import Any


@dataclass(frozen=True)
class MarketSnapshot:
    instrument: str
    last: float | None = None
    bid: float | None = None
    ask: float | None = None
    volume_24h_quote: float | None = None
    returns: tuple[float, ...] = ()
    source: str = "unknown"
    observed_at_ms: int | None = None

    @classmethod
    def from_mapping(cls, value: dict[str, Any]) -> "MarketSnapshot":
        def number(key: str) -> float | None:
            raw = value.get(key)
            if raw is None or raw == "":
                return None
            result = float(raw)
            if not isfinite(result):
                raise ValueError(f"{key} must be finite")
            return result

        returns = tuple(float(x) for x in value.get("returns", ()))
        if not all(isfinite(x) for x in returns):
            raise ValueError("returns must be finite")
        observed = value.get("observed_at_ms")
        return cls(
            instrument=str(value["instrument"]), last=number("last"),
            bid=number("bid"), ask=number("ask"),
            volume_24h_quote=number("volume_24h_quote"), returns=returns,
            source=str(value.get("source", "unknown")),
            observed_at_ms=int(observed) if observed is not None else None,
        )


@dataclass(frozen=True)
class AgentReport:
    agent: str
    status: str
    score: float | None
    findings: tuple[str, ...]
    evidence: dict[str, Any]

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)


def _quality(s: MarketSnapshot, now_ms: int, max_age_ms: int) -> AgentReport:
    missing = [name for name in ("last", "bid", "ask", "observed_at_ms")
               if getattr(s, name) is None]
    findings = []
    if missing:
        findings.append("missing:" + ",".join(missing))
    if s.observed_at_ms is not None:
        age_ms = now_ms - s.observed_at_ms
        if age_ms < -5_000:
            findings.append("timestamp_in_future")
        elif age_ms > max_age_ms:
            findings.append("stale_observation")
    if s.bid is not None and s.ask is not None and (s.bid <= 0 or s.ask <= 0 or s.bid > s.ask):
        findings.append("crossed_or_invalid_quote")
    if s.last is not None and s.last <= 0:
        findings.append("invalid_last_price")
    if s.source == "unknown":
        findings.append("source_unverified")
    ok = not findings
    return AgentReport("data_quality", "ok" if ok else "degraded", 1.0 if ok else 0.0,
                       tuple(findings or ["required_fields_present"]),
                       {"source": s.source, "observed_at_ms": s.observed_at_ms,
                        "age_ms": None if s.observed_at_ms is None else now_ms - s.observed_at_ms})


def _liquidity(s: MarketSnapshot) -> AgentReport:
    if s.bid is None or s.ask is None or s.bid <= 0 or s.ask <= 0 or s.bid > s.ask:
        return AgentReport("liquidity", "unavailable", None, ("valid_bid_ask_required",), {})
    mid = (s.bid + s.ask) / 2
    spread_bps = (s.ask - s.bid) / mid * 10_000
    return AgentReport("liquidity", "ok", max(0.0, 1.0 - min(spread_bps, 100.0) / 100.0),
                       ("spread_measured",), {"spread_bps": round(spread_bps, 4), "mid": mid})


def _momentum(s: MarketSnapshot) -> AgentReport:
    if len(s.returns) < 2:
        return AgentReport("momentum", "unavailable", None, ("at_least_two_returns_required",), {})
    total = 1.0
    for r in s.returns:
        if r <= -1:
            return AgentReport("momentum", "invalid", None, ("return_at_or_below_minus_100_percent",), {})
        total *= 1.0 + r
    compounded = total - 1.0
    score = max(-1.0, min(1.0, compounded * 10.0))
    direction = "positive" if compounded > 0 else "negative" if compounded < 0 else "flat"
    return AgentReport("momentum", "ok", score, (direction + "_momentum",),
                       {"compounded_return": compounded, "observations": len(s.returns)})


def analyze_market(snapshot: MarketSnapshot, *, now_ms: int | None = None,
                   max_age_ms: int = 120_000) -> dict[str, Any]:
    """Run independent agents and conservative consensus; never emits an order."""
    if max_age_ms <= 0:
        raise ValueError("max_age_ms must be positive")
    now_ms = int(time() * 1000) if now_ms is None else now_ms
    reports = [_quality(snapshot, now_ms, max_age_ms), _liquidity(snapshot), _momentum(snapshot)]
    usable = [r.score for r in reports if r.score is not None and r.agent != "data_quality"]
    quality_ok = reports[0].status == "ok"
    consensus = sum(usable) / len(usable) if usable and quality_ok else None
    decision = "research_only" if consensus is None else (
        "positive_bias" if consensus > 0.15 else "negative_bias" if consensus < -0.15 else "no_clear_edge")
    return {"instrument": snapshot.instrument, "mode": "analysis_only", "decision": decision,
            "consensus_score": consensus, "agents": [r.to_dict() for r in reports],
            "execution": "disabled", "onchain": "not_connected"}
