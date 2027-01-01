# OKX public WebSocket stream

The read-only adapter `okx_ai.okx_ws.stream_public` uses the official OKX endpoints on the standard TLS port 443:

- Public market data: `wss://ws.okx.com/ws/v5/public`
- Candlesticks: `wss://ws.okx.com/ws/v5/business`

Public channels supported: `tickers`, `trades`, `books`, `books5`. Candlestick channels supported include `candle1m`, `candle3m`, `candle5m`, `candle15m`, `candle30m`, `candle1H`, `candle4H`, `candle1D`, `candle1W`. Candle subscriptions must use the business socket separately from public market channels. Private account/order/position channels are rejected.

The adapter validates JSON frames, tags events with `source=okx_public_websocket` and local receive time, retains exchange timestamps in the raw payload, uses application-level ping/pong keepalive and reconnects with capped exponential backoff. Unit tests use a fake socket, not live exchange data.

Run with `python -m pip install -r requirements.txt` then `uvicorn okx_ai.api:app --host 127.0.0.1 --port 8000`. Browser relay example for public market data: `ws://127.0.0.1:8000/ws/market/BTC-USDT-SWAP?channels=tickers,trades,books5`. For candles use a separate connection, for example `ws://127.0.0.1:8000/ws/market/BTC-USDT-SWAP?channels=candle5m`.

OKX announced that port 8443 will stop accepting WebSocket connections on January 11, 2027; this adapter now uses standard port 443. No credentials, private channels, paper fills or live orders are used. End-to-end connectivity must be verified in the target runtime.
