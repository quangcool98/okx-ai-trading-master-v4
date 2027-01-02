# OKX AI Trading Master V4

An actively developed, PAPER-only trading research command center. The product target is the detailed multi-panel terminal shown in the user's 2027-01-01 reference video; this repository is not yet a finished automated trading system.

## Safety boundary

- Public OKX market-data endpoints only; no exchange credentials or private account endpoints.
- No LIVE order routes or exchange order execution.
- `/health` explicitly reports `mode: paper` and `live_execution: disabled`.
- Paper Ledger entries use caller-supplied simulated fills; they are not exchange fills.
- No on-chain provider is connected. Whale, smart-money and wallet-network panels must remain NOT CONNECTED / NO DATA.
- No paid services or deployment are enabled by this repository.

## Implemented

- `okx_ai.okx_public.OKXPublicREST`: read-only public tickers, order book, candles, recent trades, funding, public instrument metadata and exchange mark prices.
- `okx_ai.contract_valuation`: fail-closed linear/inverse derivative mark-to-market preview using public metadata and fresh exchange mark prices. The API accepts a caller-described position only and explicitly marks it `position_persisted: false` / `portfolio_included: false`; it is not connected to the ledger or execution and excludes fees/funding.
- `okx_ai.okx_ws`: public market WebSocket subscriptions with bounded reconnect, application ping/pong, source tags and separate public/business endpoints.
- `okx_ai.agents`: deterministic data-quality, liquidity and momentum research votes. Votes are research-only and do not execute trades.
- `okx_ai.paper_ledger.PaperLedger`: SQLite PAPER entry/exit accounting, fees, realized net PnL and auditable events. An additive migration now persists explicit contract metadata on open positions and exposes only fully classified rows through `contract_positions()`. Legacy quantities remain unclassified; metadata attachment now requires explicit `quantity_unit="contracts"` confirmation and an exact instrument-ID match, and is not integrated into close-PnL calculation or portfolio mark-to-market.
- `okx_ai.risk.assess_paper_risk`: deterministic fail-closed PAPER risk assessment for proposed risk, daily realized loss, drawdown and open-position count. Missing daily-PnL or equity high-water-mark baselines block approval. This is not yet wired to execution.
- `okx_ai.api`: FastAPI read-only market endpoints, browser market stream relay, and `GET /api/paper/ledger` plus `GET /api/paper/events`.
- `dashboard/index.html`: detailed responsive command-center scaffold with public market views and explicit unavailable-data states.
- `.github/workflows/tests.yml`: Python compilation and unit tests on branch pushes and pull requests.

## Run locally

```bash
python -m pip install -r requirements.txt
uvicorn okx_ai.api:app --host 127.0.0.1 --port 8000
```

Open `/docs` for the API schema. The PAPER database defaults to `/tmp/okx-v4-paper.sqlite3`; configure `PAPER_DB_PATH` and `PAPER_INITIAL_EQUITY` explicitly for persistent local operation.

## Tests

```bash
python -m compileall -q okx_ai tests
python -m unittest discover -s tests -p 'test_*.py' -v
```

## Remaining milestones

- Integrate the new fail-closed Risk Supervisor with a validated PAPER execution orchestration and trusted daily-PnL / equity high-water-mark inputs.
- Integrate contract-aware valuation with a versioned PAPER position schema; then model fees, funding and conservative slippage.
- Equity curve with marked-to-market unrealized PnL from fresh public prices.
- Event stream covering scan, signal, agent votes, risk decisions and PAPER entries/exits.
- Full frontend integration and browser end-to-end tests.
- Multi-agent council and strategy controls with audit trail.
- Verified on-chain provider integration before enabling whale / smart-money / trade-map panels.
- Runtime integration validation; Render deployment requires separate cost approval.

Never commit API secrets or enable LIVE execution.
