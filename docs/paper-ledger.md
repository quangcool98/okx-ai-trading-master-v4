# PAPER ledger read API

The SQLite ledger is local to the process host. Configure optional environment variables:
- `PAPER_DB_PATH` (default: `/tmp/okx-v4-paper.sqlite3`)
- `PAPER_INITIAL_EQUITY` (default: `0`, used only when the ledger is first created)

Read-only routes:
- `GET /api/paper/ledger` returns initial equity, realized net PnL, open positions and event count.
- `GET /api/paper/events?limit=100` returns the newest audit events (1–1000).

These routes do not open or close positions. Ledger fill methods remain internal Python methods requiring caller-supplied simulated prices; there is no HTTP trade route and no OKX private API integration. The reported equity excludes unrealized PnL because a verified mark-price valuation service has not yet been implemented. Fees are caller-configured estimates; funding, slippage, contract face value and partial fills are not modeled.

For durable production hosting, configure a persistent disk and set `PAPER_DB_PATH` to a path on that disk. No deployment or paid service is configured by this change.
