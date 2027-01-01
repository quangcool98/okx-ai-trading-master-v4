# OKX AI Trading Master V4

A read-only OKX public-market-data service and research foundation. This repository is under active development; it is not a finished trading bot.

## Safety boundary

- Public market-data endpoints only; no OKX credentials or private account endpoints.
- No order placement routes and no LIVE execution path.
- The API reports `execution: disabled`.
- On-chain / smart-money data is not connected and must never be represented with fabricated observations.
- The detailed dashboard is currently a UI scaffold; market data, charting, event tape, paper ledger and controls are not yet integrated.

## Current implementation

- `okx_ai.okx_public.OKXPublicREST`: read-only OKX REST adapter for tickers, order book, candles, recent trades and funding rate.
- `okx_ai.api`: FastAPI read-only facade exposing `/health`, `/api/markets`, `/api/orderbook/{inst_id}`, `/api/candles/{inst_id}`, `/api/trades/{inst_id}` and `/api/funding/{inst_id}`.
- `okx_ai.agents`: deterministic data-quality, liquidity and momentum analysis. It does not place orders.
- `dashboard/index.html`: detailed responsive command-center layout scaffold, with explicit no-data / not-connected labels.
- GitHub Actions compiles the Python source and runs unit tests on pushes and pull requests to `staging/paper-v1`.

## Run locally

```bash
python -m pip install -r requirements.txt
uvicorn okx_ai.api:app --host 127.0.0.1 --port 8000
```

Open `/docs` for the read-only API schema.

## Tests

```bash
python -m compileall -q okx_ai tests
python -m unittest discover -s tests -p 'test_*.py' -v
```

## Outstanding milestones

- WebSocket streaming, reconnect/backoff, rate coordination and data freshness supervision.
- Dashboard integration with verified market data and real candlestick/depth/tape rendering.
- Event stream and audit log.
- Paper ledger, simulated execution, fees/funding and position monitoring.
- Expanded multi-agent orchestration and strategy switches.
- Real on-chain provider integration for whale / smart-money / wallet-network panels.
- Backtesting, walk-forward evaluation and end-to-end validation.

No LIVE deployment or paid service should be enabled without separate explicit approval. Never commit API secrets.
