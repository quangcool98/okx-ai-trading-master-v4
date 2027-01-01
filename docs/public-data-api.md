# V4 public-data API

Run locally after installing `requirements.txt`:

```bash
uvicorn okx_ai.api:app --host 127.0.0.1 --port 8000
```

Read-only routes:
- `GET /health`
- `GET /api/markets?inst_type=SWAP`
- `GET /api/orderbook/{inst_id}?depth=20`
- `GET /api/candles/{inst_id}?bar=5m&limit=100`
- `GET /api/trades/{inst_id}?limit=100`
- `GET /api/funding/{inst_id}`

The API exposes public market data only. It has no private account routes, API-key handling, order placement, or LIVE execution. Upstream errors map to HTTP 502 and invalid parameters to HTTP 400. Every market-data response identifies `okx_public_rest` as its source. It does not claim that the dashboard is connected until a frontend adapter is implemented.

GitHub Actions runs compilation and unit tests for pushes and pull requests to `staging/paper-v1`.
