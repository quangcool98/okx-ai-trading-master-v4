import asyncio
import unittest
from unittest.mock import patch

from okx_ai.okx_ws import (
    BUSINESS_WS_URL, PUBLIC_WS_URL, _iter_frames, decode_message,
    endpoint_for, subscription_args, stream_public,
)


class Socket:
    def __init__(self, frames):
        self.frames, self.sent = list(frames), []

    async def __aenter__(self): return self
    async def __aexit__(self, *args): return False
    async def send(self, value): self.sent.append(value)
    async def recv(self):
        if not self.frames: raise StopAsyncIteration
        value = self.frames.pop(0)
        if isinstance(value, BaseException): raise value
        return value


class Connector:
    def __init__(self, frames): self.socket, self.calls = Socket(frames), []
    def __call__(self, url, **kwargs):
        self.calls.append((url, kwargs))
        return self.socket


class PublicWebSocketTests(unittest.TestCase):
    def test_subscription_is_public_and_deduplicated(self):
        self.assertEqual(subscription_args("BTC-USDT-SWAP", ("tickers", "trades", "tickers")), [
            {"channel": "tickers", "instId": "BTC-USDT-SWAP"},
            {"channel": "trades", "instId": "BTC-USDT-SWAP"},
        ])

    def test_rejects_private_channel(self):
        with self.assertRaises(ValueError): subscription_args("BTC-USDT-SWAP", ("account",))

    def test_rejects_negative_retry_count(self):
        async def collect():
            return [event async for event in stream_public("BTC-USDT-SWAP", ("trades",), max_retries=-1)]
        with self.assertRaises(ValueError): asyncio.run(collect())

    def test_decode_rejects_invalid_json(self):
        with self.assertRaises(ValueError): decode_message("not-json")

    def test_decode_preserves_payload(self):
        self.assertEqual(decode_message('{"arg":{"channel":"trades"},"data":[]}')["arg"]["channel"], "trades")

    def test_application_ping_receives_pong(self):
        socket = Socket([asyncio.TimeoutError(), "pong", '{"arg":{"channel":"trades"},"data":[]}'])
        async def collect():
            return [frame async for frame in _iter_frames(socket)]
        with patch("okx_ai.okx_ws.IDLE_TIMEOUT_SECONDS", 0.001):
            frames = asyncio.run(collect())
        self.assertEqual(frames, ['{"arg":{"channel":"trades"},"data":[]}'])
        self.assertEqual(socket.sent, ["ping"])

    def test_routes_candles_to_business_socket(self):
        self.assertEqual(endpoint_for(("tickers",)), PUBLIC_WS_URL)
        self.assertEqual(endpoint_for(("candle5m",)), BUSINESS_WS_URL)
        with self.assertRaises(ValueError): endpoint_for(("tickers", "candle5m"))

    def test_rejects_8443_endpoint(self):
        async def collect():
            return [x async for x in stream_public("BTC-USDT", ("trades",), url="wss://ws.okx.com:8443/ws/v5/public")]
        with self.assertRaises(ValueError): asyncio.run(collect())

    def test_stream_subscribes_and_tags_source_then_stops_on_clean_close(self):
        connector = Connector(['{"event":"subscribe"}', '{"arg":{"channel":"trades"},"data":[{"tradeId":"1"}]}'])
        async def collect():
            return [event async for event in stream_public("BTC-USDT-SWAP", ("trades",), connect=connector, max_retries=0)]
        events = asyncio.run(collect())
        self.assertEqual(len(events), 1)
        self.assertEqual(events[0]["source"], "okx_public_websocket")
        self.assertIn("received_at_ms", events[0])
        self.assertEqual(events[0]["payload"]["data"][0]["tradeId"], "1")
        self.assertIn('"op": "subscribe"', connector.socket.sent[0])
        self.assertEqual(connector.calls[0][0], PUBLIC_WS_URL)


if __name__ == "__main__": unittest.main()
