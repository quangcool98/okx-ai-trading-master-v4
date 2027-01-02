"""Read-only OKX public REST adapter. It never authenticates or submits orders."""
from __future__ import annotations
import json, time
from dataclasses import dataclass
from typing import Any, Callable
from urllib.error import HTTPError, URLError
from urllib.parse import urlencode
from urllib.request import Request, urlopen

BASE_URL = "https://openapi.okx.com"

class OKXPublicError(RuntimeError):
    """Transport, HTTP, or OKX API error."""

@dataclass(frozen=True)
class MarketTicker:
    instrument_id: str
    last: float
    bid: float
    ask: float
    quote_volume_24h: float
    timestamp_ms: int
    source: str = "okx_public_rest"
    @property
    def spread_fraction(self) -> float:
        mid = (self.bid + self.ask) / 2
        return (self.ask - self.bid) / mid if mid > 0 else 1.0

@dataclass(frozen=True)
class OrderBook:
    instrument_id: str
    bids: tuple[tuple[float, float], ...]
    asks: tuple[tuple[float, float], ...]
    timestamp_ms: int
    source: str = "okx_public_rest"

@dataclass(frozen=True)
class Candle:
    timestamp_ms: int
    open: float
    high: float
    low: float
    close: float
    volume: float
    quote_volume: float
    confirmed: bool
    source: str = "okx_public_rest"



@dataclass(frozen=True)
class Instrument:
    instrument_id: str
    instrument_type: str
    state: str
    tick_size: float
    lot_size: float
    min_size: float
    contract_value: float | None
    contract_multiplier: float | None
    contract_value_currency: str | None
    contract_type: str | None
    settlement_currency: str | None
    fetched_at_ms: int
    source: str = "okx_public_rest"

@dataclass(frozen=True)
class MarkPrice:
    instrument_id: str
    mark_price: float
    timestamp_ms: int
    source: str = "okx_public_rest"

class OKXPublicREST:
    """Stdlib-only read-only adapter for OKX public market data."""
    def __init__(self, base_url: str = BASE_URL, timeout: float = 8.0,
                 opener: Callable[..., Any] | None = None, clock_ms: Callable[[], int] | None = None):
        if not base_url.startswith("https://"): raise ValueError("base_url must use HTTPS")
        if timeout <= 0: raise ValueError("timeout must be positive")
        self.base_url, self.timeout = base_url.rstrip("/"), timeout
        self._opener = opener or urlopen
        self._clock_ms = clock_ms or (lambda: int(time.time() * 1000))

    def _get(self, path: str, params: dict[str, str] | None = None) -> list[dict[str, Any]]:
        query = "?" + urlencode(params) if params else ""
        request = Request(self.base_url + path + query, headers={"User-Agent": "OKX-AI-Trading-Master/4-public-data"})
        try:
            with self._opener(request, timeout=self.timeout) as response: raw = response.read()
        except (HTTPError, URLError, TimeoutError, OSError) as exc:
            raise OKXPublicError(f"OKX transport failure: {exc}") from exc
        try: payload = json.loads(raw.decode("utf-8"))
        except (UnicodeDecodeError, json.JSONDecodeError) as exc: raise OKXPublicError("OKX returned invalid JSON") from exc
        if not isinstance(payload, dict) or payload.get("code") != "0":
            code = payload.get("code", "unknown") if isinstance(payload, dict) else "invalid_payload"
            msg = payload.get("msg", "invalid response") if isinstance(payload, dict) else "invalid response"
            raise OKXPublicError(f"OKX API error {code}: {msg}")
        data = payload.get("data")
        if not isinstance(data, list): raise OKXPublicError("OKX response data is not a list")
        return data

    @staticmethod
    def _number(value: Any, field: str, positive: bool = False) -> float:
        try: number = float(value)
        except (TypeError, ValueError) as exc: raise OKXPublicError(f"invalid numeric field: {field}") from exc
        if number != number or number in (float("inf"), float("-inf")) or (positive and number <= 0):
            raise OKXPublicError(f"out-of-range numeric field: {field}")
        return number

    def get_tickers(self, inst_type: str = "SWAP") -> list[MarketTicker]:
        rows = self._get("/api/v5/market/tickers", {"instType": inst_type})
        result = []
        for row in rows:
            try:
                bid = self._number(row.get("bidPx"), "bidPx", True)
                ask = self._number(row.get("askPx"), "askPx", True)
                last = self._number(row.get("last"), "last", True)
                if ask < bid: continue
                result.append(MarketTicker(str(row["instId"]), last, bid, ask,
                    self._number(row.get("volCcy24h", "0"), "volCcy24h"), int(row["ts"])))
            except (KeyError, ValueError, OKXPublicError): continue
        return result

    def get_order_book(self, inst_id: str, depth: int = 20) -> OrderBook:
        if not inst_id or not 1 <= depth <= 400: raise ValueError("inst_id is required and depth must be 1..400")
        rows = self._get("/api/v5/market/books", {"instId": inst_id, "sz": str(depth)})
        if not rows: raise OKXPublicError("empty order book")
        row = rows[0]
        def levels(name: str) -> tuple[tuple[float, float], ...]:
            values = []
            for level in row.get(name, []):
                if len(level) < 2: continue
                values.append((self._number(level[0], name+".price", True), self._number(level[1], name+".size", True)))
            return tuple(values)
        bids, asks = levels("bids"), levels("asks")
        if not bids or not asks or bids[0][0] > asks[0][0]: raise OKXPublicError("invalid or crossed order book")
        return OrderBook(inst_id, bids, asks, int(row["ts"]))

    def get_candles(self, inst_id: str, bar: str = "5m", limit: int = 100) -> list[Candle]:
        if not inst_id or not bar or not 1 <= limit <= 300: raise ValueError("inst_id, bar and limit 1..300 are required")
        rows = self._get("/api/v5/market/candles", {"instId": inst_id, "bar": bar, "limit": str(limit)})
        result = []
        for row in rows:
            if len(row) < 9: continue
            try:
                # OKX candle layout: ts,o,h,l,c,vol,volCcy,volCcyQuote,confirm.
                # The normalized quote volume is volCcyQuote (index 7), not volCcy (index 6).
                result.append(Candle(
                    timestamp_ms=int(row[0]),
                    open=self._number(row[1], "open", True),
                    high=self._number(row[2], "high", True),
                    low=self._number(row[3], "low", True),
                    close=self._number(row[4], "close", True),
                    volume=self._number(row[5], "volume"),
                    quote_volume=self._number(row[7], "quote_volume"),
                    confirmed=row[8] == "1",
                ))
            except (ValueError, OKXPublicError):
                continue
        return result

    def get_recent_trades(self, inst_id: str, limit: int = 100) -> list[dict[str, Any]]:
        if not inst_id or not 1 <= limit <= 500: raise ValueError("inst_id is required and limit must be 1..500")
        rows = self._get("/api/v5/market/trades", {"instId": inst_id, "limit": str(limit)})
        result = []
        for row in rows:
            try:
                result.append({"instrument_id": inst_id, "trade_id": str(row["tradeId"]),
                    "price": self._number(row["px"], "px", True), "size": self._number(row["sz"], "sz", True),
                    "side": row["side"], "timestamp_ms": int(row["ts"]), "source": "okx_public_rest"})
            except (KeyError, ValueError, OKXPublicError): continue
        return result

    def get_funding_rate(self, inst_id: str) -> dict[str, Any]:
        if not inst_id: raise ValueError("inst_id is required")
        rows = self._get("/api/v5/public/funding-rate", {"instId": inst_id})
        if not rows: raise OKXPublicError("funding rate unavailable")
        row = rows[0]
        return {"instrument_id": inst_id, "funding_rate": self._number(row["fundingRate"], "fundingRate"),
            "next_funding_time_ms": int(row["nextFundingTime"]), "timestamp_ms": self._clock_ms(),
            "source": "okx_public_rest"}

    def get_mark_price(self, inst_type: str, inst_id: str) -> MarkPrice:
        """Fetch the exchange mark price and its exchange timestamp (read-only)."""
        if inst_type not in {"SWAP", "FUTURES"} or not inst_id:
            raise ValueError("derivative inst_type and inst_id are required")
        rows = self._get("/api/v5/public/mark-price", {"instType": inst_type, "instId": inst_id})
        row = next((item for item in rows if item.get("instId") == inst_id), None)
        if row is None:
            raise OKXPublicError("mark price unavailable for instrument")
        try:
            return MarkPrice(inst_id, self._number(row["markPx"], "markPx", True), int(row["ts"]))
        except (KeyError, ValueError) as exc:
            raise OKXPublicError("invalid mark-price response") from exc

    def get_instruments(self, inst_type: str = "SWAP") -> list[Instrument]:
        """Fetch public instrument precision and contract metadata; no authentication."""
        if inst_type not in {"SPOT", "MARGIN", "SWAP", "FUTURES", "OPTION"}:
            raise ValueError("unsupported instrument type")
        rows = self._get("/api/v5/public/instruments", {"instType": inst_type})
        fetched_at = self._clock_ms()
        result: list[Instrument] = []
        for row in rows:
            try:
                ct_val = row.get("ctVal")
                ct_mult = row.get("ctMult")
                result.append(Instrument(
                    instrument_id=str(row["instId"]),
                    instrument_type=str(row["instType"]),
                    state=str(row["state"]),
                    tick_size=self._number(row["tickSz"], "tickSz", True),
                    lot_size=self._number(row["lotSz"], "lotSz", True),
                    min_size=self._number(row["minSz"], "minSz", True),
                    contract_value=self._number(ct_val, "ctVal", True) if ct_val not in (None, "") else None,
                    contract_multiplier=self._number(ct_mult, "ctMult", True) if ct_mult not in (None, "") else None,
                    contract_value_currency=str(row["ctValCcy"]) if row.get("ctValCcy") else None,
                    contract_type=str(row["ctType"]).lower() if row.get("ctType") else None,
                    settlement_currency=str(row["settleCcy"]) if row.get("settleCcy") else None,
                    fetched_at_ms=fetched_at,
                ))
            except (KeyError, ValueError, OKXPublicError):
                continue
        return result
