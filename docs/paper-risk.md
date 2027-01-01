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
