# PAPER ledger

`okx_ai.paper_ledger.PaperLedger` is a local SQLite audit ledger for simulated positions only.

It does not connect to OKX, fetch prices, calculate executable fills, or submit orders. The caller supplies an assumed entry/exit price and quantity; the ledger records those assumptions as PAPER events. Fees are estimated as `quantity * price * fee_rate` on both entry and exit. Funding, slippage, partial fills, contract multipliers and mark-price valuation are not modeled yet.

Example:

```python
from okx_ai.paper_ledger import PaperLedger

ledger = PaperLedger("/var/data/v4-paper.sqlite3", initial_equity=100.0)
position = ledger.open_position("BTC-USDT-SWAP", "long", 0.001, 90000.0)
closed = ledger.close_position(position.position_id, 90500.0)
print(closed["net_pnl"])
print(ledger.snapshot())
```

The ledger is intentionally not exposed as an HTTP order endpoint. It has no LIVE mode or exchange credentials. Do not treat caller-supplied prices as exchange-confirmed fills.
