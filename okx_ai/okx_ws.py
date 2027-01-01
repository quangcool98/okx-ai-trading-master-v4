"""Reconnectable read-only OKX public/business WebSocket stream."""
from __future__ import annotations

import asyncio
import json
import time
from collections.abc import AsyncIterator, Callable
from typing import Any

PUBLIC_WS_URL = "wss://ws.okx.com/ws/v5/public"
BUSINESS_WS_URL = "wss://ws.okx.com/ws/v5/business"
PUBLIC_CHANNELS = {"tickers", "trades", "books", "books5"}
CANDLE_CHANNELS = {f"candle{x}" for x in (
    "1m", "3m", "5m", "15m", "30m", "1H", "2H", "4H",
    "6H", "12H", "1D", "2D", "3D", "1W", "1M", "3M"
)}
ALLOWED_CHANNELS = PUBLIC_CHANNELS | CANDLE_CHANNELS
IDLE_TIMEOUT_SECONDS = 25
PONG_TIMEOUT_SECONDS = 10


def subscription_args(inst_id: str, channels: tuple[str, ...]) -> list[dict[str, str]]:
    if not inst_id or not inst_id.strip():
        raise ValueError("inst_id is required")
    if not channels or any(channel not in ALLOWED_CHANNELS for channel in channels):
        raise ValueError("unsupported or empty OKX public/business channel list")
    return [{"channel": channel, "instId": inst_id} for channel in dict.fromkeys(channels)]


def endpoint_for(channels: tuple[str, ...]) -> str:
    if any(channel in CANDLE_CHANNELS for channel in channels):
        if any(channel not in CANDLE_CHANNELS for channel in channels):
            raise ValueError("candles use the OKX business socket; subscribe separately from public channels")
        return BUSINESS_WS_URL
    return PUBLIC_WS_URL


def decode_message(raw: str | bytes) -> dict[str, Any]:
    try:
        payload = json.loads(raw)
    except (TypeError, UnicodeDecodeError, json.JSONDecodeError) as exc:
        raise ValueError("invalid OKX WebSocket JSON") from exc
    if not isinstance(payload, dict):
        raise ValueError("OKX WebSocket message must be an object")
    if payload.get("event") == "error":
        raise RuntimeError(
            f"OKX subscription error {payload.get('code', 'unknown')}: {payload.get('msg', '')}"
        )
    return payload


async def _iter_frames(socket: Any) -> AsyncIterator[str | bytes]:
    """Apply OKX's application-level text ping/pong keepalive."""
    while True:
        try:
            raw = await asyncio.wait_for(socket.recv(), timeout=IDLE_TIMEOUT_SECONDS)
        except StopAsyncIteration:
            return
        except asyncio.TimeoutError:
            await socket.send("ping")
            try:
                raw = await asyncio.wait_for(socket.recv(), timeout=PONG_TIMEOUT_SECONDS)
            except StopAsyncIteration:
                return
            if raw == "pong":
                continue
        if raw == "pong":
            continue
        yield raw


async def stream_public(
    inst_id: str,
    channels: tuple[str, ...] = ("tickers", "trades", "books5"),
    *,
    url: str | None = None,
    connect: Callable[..., Any] | None = None,
    max_retries: int | None = None,
    base_backoff: float = 1.0,
) -> AsyncIterator[dict[str, Any]]:
    """Yield public market frames with provenance and capped reconnect backoff.

    Public market channels use /public; candlesticks use /business. No private
    channel or authenticated connection is supported. max_retries=0 is bounded.
    """
    if base_backoff < 0:
        raise ValueError("base_backoff cannot be negative")
    if max_retries is not None and max_retries < 0:
        raise ValueError("max_retries cannot be negative")
    args = subscription_args(inst_id, channels)
    target_url = url or endpoint_for(channels)
    if not target_url.startswith("wss://") or ":8443" in target_url:
        raise ValueError("use a secure OKX WebSocket URL on the standard port 443")
    if connect is None:
        try:
            from websockets.asyncio.client import connect as ws_connect
        except ImportError as exc:
            raise RuntimeError("install websockets to enable public streaming") from exc
        connect = ws_connect

    failures = 0
    while max_retries is None or failures <= max_retries:
        try:
            async with connect(target_url, ping_interval=None, close_timeout=5) as socket:
                await socket.send(json.dumps({"op": "subscribe", "args": args}))
                async for raw in _iter_frames(socket):
                    payload = decode_message(raw)
                    if payload.get("event") in {"subscribe", "pong"}:
                        continue
                    yield {
                        "source": "okx_public_websocket",
                        "received_at_ms": time.time_ns() // 1_000_000,
                        "payload": payload,
                    }
            if max_retries == 0:
                return
            failures += 1
        except asyncio.CancelledError:
            raise
        except Exception:
            failures += 1
            if max_retries is not None and failures > max_retries:
                raise
        if max_retries is not None and failures > max_retries:
            return
        await asyncio.sleep(min(base_backoff * (2 ** (failures - 1)), 30.0))
