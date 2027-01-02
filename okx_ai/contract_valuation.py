"""Read-only contract-aware valuation for PAPER position previews."""
from __future__ import annotations
import math
from typing import Literal
from .okx_public import Instrument

def value_derivative_position(instrument: Instrument, side: Literal["long", "short"],
    contracts: float, entry_price: float, mark_price: float, mark_timestamp_ms: int,
    now_ms: int, max_age_ms: int = 30_000) -> dict:
    """Calculate gross unrealized PnL from OKX contract metadata and a fresh mark price."""
    values = (contracts, entry_price, mark_price)
    if side not in ("long", "short"):
        raise ValueError("side must be long or short")
    if any(isinstance(v, bool) or not isinstance(v, (int, float)) or not math.isfinite(v) or v <= 0 for v in values):
        raise ValueError("contracts and prices must be finite and positive")
    if any(isinstance(v, bool) or not isinstance(v, int) or v <= 0 for v in (mark_timestamp_ms, now_ms, max_age_ms)):
        raise ValueError("timestamps and max_age_ms must be positive integers")
    age = now_ms - mark_timestamp_ms
    if age < 0 or age > max_age_ms:
        raise ValueError("mark price is stale or from the future")
    if instrument.instrument_type not in {"SWAP", "FUTURES"} or instrument.state != "live":
        raise ValueError("instrument is not a live derivative")
    if instrument.contract_type not in {"linear", "inverse"}:
        raise ValueError("unsupported or missing contract type")
    if instrument.contract_value is None or instrument.contract_multiplier is None:
        raise ValueError("contract value or multiplier unavailable")
    if not instrument.settlement_currency or not instrument.contract_value_currency:
        raise ValueError("contract currency metadata unavailable")
    if instrument.lot_size <= 0 or instrument.min_size <= 0:
        raise ValueError("invalid lot metadata")
    steps = contracts / instrument.lot_size
    if contracts + 1e-12 < instrument.min_size or not math.isclose(steps, round(steps), rel_tol=0, abs_tol=1e-8):
        raise ValueError("contract quantity violates minSz or lotSz")
    face = instrument.contract_value * instrument.contract_multiplier * contracts
    direction = 1.0 if side == "long" else -1.0
    if instrument.contract_type == "linear":
        pnl = direction * face * (mark_price - entry_price)
        notional = face * mark_price
        exposure = face
        notional_unit = instrument.settlement_currency
    else:
        pnl = direction * face * (1.0 / entry_price - 1.0 / mark_price)
        notional = face
        exposure = face / mark_price
        notional_unit = instrument.contract_value_currency
    return {
        "instrument_id": instrument.instrument_id, "contract_type": instrument.contract_type,
        "side": side, "contracts": float(contracts), "underlying_exposure": exposure,
        "notional": notional, "notional_unit": notional_unit,
        "entry_price": float(entry_price), "mark_price": float(mark_price),
        "gross_unrealized_pnl": pnl, "pnl_currency": instrument.settlement_currency,
        "fees_included": False, "funding_included": False, "mark_age_ms": age,
        "source": "okx_public_rest",
        "provenance": "OKX public instrument metadata plus exchange mark price; gross PnL only.",
    }
