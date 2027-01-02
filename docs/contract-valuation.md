# Contract-aware PAPER valuation

The read-only route /api/paper/valuation/{inst_type}/{inst_id} accepts a caller-described PAPER position and obtains public instrument metadata plus the exchange mark price. It does not access private account data or create orders.

Required query fields: side (long or short), contracts and entry_price. Only SWAP and FUTURES are accepted. Metadata must identify a live linear or inverse contract and include face value, multiplier, value currency and settlement currency. Contract count must satisfy minSz and lotSz.

Linear gross unrealized PnL:
sign × contracts × ctVal × ctMult × (markPx − entryPx).

Inverse gross unrealized PnL:
sign × contracts × ctVal × ctMult × (1 / entryPx − 1 / markPx).

The sign is positive for long and negative for short. PnL is reported in the instrument settlement currency. Linear notional is face exposure multiplied by mark price; inverse notional is fixed face value.

The mark-price timestamp is checked against max_age_ms (default 30 seconds). Future-dated and stale marks are rejected. This preview is gross: fees, funding, margin tiers, liquidation, slippage and partial fills are not included. It is not connected to PaperLedger and is not a simulated fill or risk approval. The API response explicitly sets `position_persisted: false`, `portfolio_included: false`, and `position_source: caller_supplied_query`; consumers must not aggregate this preview into the portfolio or Equity Curve. Missing metadata fails closed.

Reference: OKX Help, “Mark price and Last price”, updated 11 August 2026:
https://www.okx.com/help/ii-mark-price-and-last-price

## Persistent ledger boundary

The SQLite ledger can persist explicit contract metadata on an open position, but the legacy `close_position()` accounting formula assumes quantity is an underlying-asset amount. It must not be applied to a contract count. Therefore, closing a position whose `quantity_unit` is `contracts` currently fails closed and leaves the position open and unchanged. This is intentional until contract-aware entry-fee capture, linear/inverse exit settlement, fee currency handling and funding accounting are implemented together. Do not manually reinterpret a legacy quantity as contracts.


## Explicit metadata attachment guard

Attaching contract metadata to a persisted position now requires both an explicit `quantity_unit="contracts"` confirmation and an `instrument_id` that exactly matches the position's stored instrument. Public instrument metadata alone is not proof that a legacy position quantity represents contracts. A mismatched instrument or unconfirmed unit is rejected and leaves the row unclassified. This remains metadata persistence only; it does not convert quantities, create fills, or enable execution.
