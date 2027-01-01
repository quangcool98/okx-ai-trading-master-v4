import asyncio
import json
import unittest

from okx_ai.okx_ws import decode_message, subscription_args, stream_public


class Socket:
    def __init__(self, frames):
        self.frames, self.sent = frames, []

    async def __aenter__(self):
        return self

    async def __aexit__(self, *args):
        return False

    async def send(self, value):
        self.sent.append(json.loads(value))

    def __aiter__(self):
        self.iterator = iter(self.frames)
        return self

    async def __anext__(self):
        try:
            return next(self.iterator)
        except StopIteration:
            raise StopAsyncIteration


class Connector:
    def __init__(self, frames):
        self.socket, self.calls = Socket(frames), []

    def __call__(self, url, **kwargs):
        self.calls.append((url, kwargs))
        return self.socket


class PublicWebSocketTests(unittest.TestCase):
    def test_subscription_is_public_and_deduplicated(self):
        self.assertEqual(
            subscription_args("BTC-USDT-SWAP", ("tickers", "trades", "tickers")),
            [
                {"channel": "tickers", "instId": "BTC-USDT-SWAP"},
                {"channel": "trades", "instId": "BTC-USDT-SWAP"},
            ],
        )

    def test_rejects_private_channel(self):
        with self.assertRaises(ValueError):
            subscription_args("BTC-USDT-SWAP", ("account",))

    def test_rejects_negative_retry_count(self):
        async def collect():
            return [event async for event in stream_public(
                "BTC-USDT-SWAP", ("trades",), max_retries=-1
            )]
        with self.assertRaises(ValueError):
            asyncio.run(collect())

    def test_decode_rejects_invalid_json(self):
        with self.assertRaises(ValueError):
            decode_message("not-json")

    def test_decode_preserves_payload(self):
        self.assertEqual(
            decode_message('{"arg":{"channel":"trades"},"data":[]}')["arg"]["channel"],
            "trades",
        )

    def test_stream_subscribes_and_tags_source_then_stops_on_clean_close(self):
        connector = Connector([
            '{"event":"subscribe"}',
            '{"arg":{"channel":"trades"},"data":[{"tradeId":"1"}]}',
        ])

        async def collect():
            return [
                event async for event in stream_public(
                    "BTC-USDT-SWAP", ("trades",), connect=connector, max_retries=0
                )
            ]

        events = asyncio.run(collect())
        self.assertEqual(len(events), 1)
        self.assertEqual(events[0]["source"], "okx_public_websocket")
        self.assertIn("received_at_ms", events[0])
        self.assertEqual(events[0]["payload"]["data"][0]["tradeId"], "1")
        self.assertEqual(connector.socket.sent[0]["op"], "subscribe")
        self.assertEqual(len(connector.calls), 1)


if __name__ == "__main__":
    unittest.main()
