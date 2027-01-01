## OKX public market-data adapter

`okx_ai.okx_public.OKXPublicREST` is a read-only, standard-library adapter for public OKX REST endpoints:
- `/api/v5/market/tickers` (ticker and 24h quote volume)
- `/api/v5/market/books` (bid/ask depth)
- `/api/v5/market/candles` (OHLCV and completed-candle flag)
- `/api/v5/market/trades` (recent public trades)
- `/api/v5/public/funding-rate` (current funding observation)

Every normalized observation carries the `okx_public_rest` provenance label. Invalid/crossed quotes and malformed responses are rejected or skipped; API/transport failures raise `OKXPublicError`. This adapter does not use credentials and cannot submit orders. WebSocket streaming, reconnect/backoff, cache/rate coordination, dashboard integration and end-to-end live-feed validation remain separate milestones.

Run tests: `python -m unittest discover -s tests -p 'test_*.py' -v`.
