"""Deterministic PAPER risk gate. It evaluates supplied measurements only.

This module never places, prepares, or routes exchange orders. Missing daily
P&L or equity high-water-mark inputs fail closed for entry approval.
"""
from __future__ import annotations

from dataclasses import asdict, dataclass
import math


class RiskInputError(ValueError):
    """Invalid risk measurement or limit."""


@dataclass(frozen=True)
class RiskLimits:
    risk_per_trade_fraction: float = 0.0025
    daily_loss_fraction: float = 0.01
    max_drawdown_fraction: float = 0.05
    max_open_positions: int = 1

    def __post_init__(self) -> None:
        for name in ("risk_per_trade_fraction", "daily_loss_fraction", "max_drawdown_fraction"):
            value = getattr(self, name)
            if isinstance(value, bool) or not isinstance(value, (int, float)) or not math.isfinite(value) or not 0 < value <= 1:
                raise RiskInputError(f"{name} must be finite and between 0 and 1")
        if isinstance(self.max_open_positions, bool) or not isinstance(self.max_open_positions, int) or self.max_open_positions < 1:
            raise RiskInputError("max_open_positions must be a positive integer")


@dataclass(frozen=True)
class RiskMetrics:
    equity: float
    peak_equity: float | None
    realized_day_pnl: float | None
    open_positions: int
    proposed_risk_amount: float


def _finite_nonnegative(name: str, value: float) -> float:
    if isinstance(value, bool) or not isinstance(value, (int, float)) or not math.isfinite(value) or value < 0:
        raise RiskInputError(f"{name} must be finite and non-negative")
    return float(value)


def assess_paper_risk(metrics: RiskMetrics, limits: RiskLimits = RiskLimits()) -> dict:
    """Return an auditable gate result; unavailable baselines fail closed."""
    equity = _finite_nonnegative("equity", metrics.equity)
    proposed = _finite_nonnegative("proposed_risk_amount", metrics.proposed_risk_amount)
    if equity <= 0:
        raise RiskInputError("equity must be positive to assess entry risk")
    if isinstance(metrics.open_positions, bool) or not isinstance(metrics.open_positions, int) or metrics.open_positions < 0:
        raise RiskInputError("open_positions must be a non-negative integer")

    checks: list[dict] = []
    if metrics.realized_day_pnl is None:
        checks.append({"name": "daily_loss", "status": "unavailable", "reason": "daily_pnl_baseline_missing"})
    else:
        pnl = metrics.realized_day_pnl
        if isinstance(pnl, bool) or not isinstance(pnl, (int, float)) or not math.isfinite(pnl):
            raise RiskInputError("realized_day_pnl must be finite")
        loss_fraction = max(0.0, -float(pnl)) / equity
        checks.append({"name": "daily_loss", "status": "blocked" if loss_fraction >= limits.daily_loss_fraction else "pass",
                       "observed_fraction": loss_fraction, "limit_fraction": limits.daily_loss_fraction})

    if metrics.peak_equity is None:
        checks.append({"name": "drawdown", "status": "unavailable", "reason": "equity_high_water_mark_missing"})
    else:
        peak = _finite_nonnegative("peak_equity", metrics.peak_equity)
        if peak < equity:
            raise RiskInputError("peak_equity cannot be below current equity")
        drawdown = 0.0 if peak == 0 else (peak - equity) / peak
        checks.append({"name": "drawdown", "status": "blocked" if drawdown >= limits.max_drawdown_fraction else "pass",
                       "observed_fraction": drawdown, "limit_fraction": limits.max_drawdown_fraction})

    risk_fraction = proposed / equity
    checks.append({"name": "per_trade_risk", "status": "blocked" if risk_fraction > limits.risk_per_trade_fraction else "pass",
                   "observed_fraction": risk_fraction, "limit_fraction": limits.risk_per_trade_fraction})
    checks.append({"name": "position_count", "status": "blocked" if metrics.open_positions >= limits.max_open_positions else "pass",
                   "observed": metrics.open_positions, "limit": limits.max_open_positions})

    unavailable = any(x["status"] == "unavailable" for x in checks)
    blocked = any(x["status"] == "blocked" for x in checks)
    approved = not unavailable and not blocked
    return {"mode": "paper", "decision": "approved" if approved else "blocked",
            "reason": "all_checks_passed" if approved else ("risk_limit_exceeded" if blocked else "required_baseline_unavailable"),
            "entry_approval": approved, "execution": "disabled",
            "limits": asdict(limits), "checks": checks}
