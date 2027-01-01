# OKX public WebSocket stream

The read-only adapter `okx_ai.okx_ws.stream_public` connects to the official public endpoint `wss://ws.okx.com:8443/ws/v5/public`. Supported channels are `tickers`, `trades`, `books` and `books5`. Private account/order/position channels are rejected.

It subscribes, validates JSON frames, tags events with `source=okx_public_websocket` and local receive time, and reconnects with capped exponential backoff. Exchange timestamps remain in the raw upstream payload. Unit tests use a fake socket, not live exchange data.

Run with `python -m pip install -r requirements.txt` then `uvicorn okx_ai.api:app --host 127.0.0.1 --port 8000`. Browser relay: `ws://127.0.0.1:8000/ws/market/BTC-USDT-SWAP?channels=tickers,trades,books5`.

No credentials, private channels, paper fills or live orders are used. End-to-end connectivity must be verified in the target runtime.
