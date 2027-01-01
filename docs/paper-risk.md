# PAPER Risk Supervisor

`okx_ai.risk.assess_paper_risk` is a deterministic, pure-function gate for
research and PAPER workflow development. It has no exchange client, database
write, credential handling, or order execution capability.

Default limits:
- Risk budget per proposed trade: 0.25% of current equity.
- Daily realized-loss threshold: 1% of current equity.
- Drawdown threshold from supplied equity high-water mark: 5%.
- Maximum open positions: 1.

The caller must supply current equity, the equity high-water mark, realized
P&L for the current day, open-position count, and proposed monetary risk.
Missing daily P&L or high-water-mark baselines produce a blocked result:
`entry_approval=false`. The function does not infer daily P&L from lifetime
ledger totals, and does not infer a high-water mark from current equity.

The proposed risk amount is a caller-supplied estimate. It is not a position
sizing or contract valuation engine. Contract face value, lot size, funding,
slippage, partial fills and exchange-specific fee tiers are not modeled here.
Do not connect this gate to any LIVE order path.

Run tests:

```bash
python -m unittest tests.test_paper_risk -v
```


## Read-only API preview

`GET /api/paper/risk?proposed_risk_amount=...` exposes a read-only preview of the PAPER risk gate. It reads the
local ledger equity and open-position count. Until trusted daily realized PnL
and an equity high-water mark are persisted, the response deliberately remains
blocked with `entry_approval=false`. If PAPER initial equity is zero or
unset, it also blocks with `positive_equity_baseline_unavailable`. This
endpoint does not create, submit, or prepare an order.

## Persisted ledger context

The read-only API now derives its UTC daily realized PnL and realized-equity
high-water mark from every persisted `paper_exit` event in SQLite. It does
not use the 1000-event display limit, and reports the source, UTC as-of time,
and completeness flag in `risk_context`. The high-water mark is the maximum
of initial equity and each subsequent realized-equity point.

This remains a realized-only accounting baseline: open-position mark-to-market,
unrealized PnL, funding, contract multipliers, and exchange execution costs
beyond the caller-supplied fee rate are not included. A risk preview marked
`approved` means only that the supplied PAPER measurements passed the
deterministic gate; it does not create, stage, or execute a trade. There is
still no HTTP entry/exit route or LIVE execution path.

Historical query behavior: when `risk_context(as_of=...)` is used, events later
than the UTC cutoff are excluded from realized PnL, daily PnL, equity, and
high-water-mark calculations. Future-dated events are still parsed and
validated before exclusion, so malformed ledger history remains fail-closed.


Historical `as_of` queries reconstruct open-position counts from `paper_entry` and `paper_exit` events visible at the cutoff. Current position-table status is not used for historical counts.
