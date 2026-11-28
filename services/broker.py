import csv
import io
import queue
import threading
import time
from collections.abc import Iterator
from datetime import date
from typing import Any

import httpx

from services.util import iter_chunks

_CHUNKS = {
    "minute": 60,
    "5minute": 100,
    "15minute": 100,
    "day": 2000,
}
_BASE = "https://api.kite.trade"
_GAP_S = 1 / 3
_TIMEOUT_S = 30.0
_RETRIES = 3


class ZerodhaBroker:
    def __init__(self, api_key: str, access_token: str) -> None:
        self.api_key = api_key
        self.access_token = access_token
        self._symbols: dict[str, int] | None = None
        self._pace = threading.Lock()
        self._last = 0.0

    def token_for(self, symbol: str) -> int:
        if self._symbols is None:
            response = httpx.get(f"{_BASE}/instruments/NSE", headers=self._headers(), timeout=60.0)
            if response.status_code == 403:
                raise PermissionError("Invalid access token")
            response.raise_for_status()
            self._symbols = self.parse_instruments(response.text)
        key = symbol.strip().upper()
        if key not in self._symbols:
            raise KeyError(key)
        return self._symbols[key]

    @staticmethod
    def parse_instruments(text: str) -> dict[str, int]:
        symbols: dict[str, int] = {}
        for row in csv.DictReader(io.StringIO(text)):
            symbol = (row.get("tradingsymbol") or "").strip().upper()
            if symbol and row.get("instrument_token"):
                symbols[symbol] = int(row["instrument_token"])
        return symbols

    def history(self, token: int, interval: str, start: date, end: date) -> list[Any]:
        candles: list[Any] = []
        for chunk in self.iter_history(token, interval, start, end):
            candles.extend(chunk)
        return candles

    def iter_history(self, token: int, interval: str, start: date, end: date) -> Iterator[list[Any]]:
        if start > end:
            return
        with httpx.Client(timeout=_TIMEOUT_S, base_url=_BASE) as client:
            for win_start, win_end in iter_chunks(start, end, _CHUNKS[interval]):
                yield self._fetch_chunk(client, token, interval, win_start, win_end)

    def chunk(self, token: int, interval: str, start: date, end: date) -> list[Any]:
        if start > end:
            return []
        with httpx.Client(timeout=_TIMEOUT_S, base_url=_BASE) as client:
            return self._fetch_chunk(client, token, interval, start, end)

    def _fetch_chunk(self, client: httpx.Client, token: int, interval: str, start: date, end: date) -> list[Any]:
        error: Exception | None = None
        for _attempt in range(_RETRIES):
            self._wait_gap()
            try:
                response = client.get(
                    f"/instruments/historical/{token}/{interval}",
                    params={
                        "from": f"{start.isoformat()} 00:00:00",
                        "to": f"{end.isoformat()} 23:59:59",
                    },
                    headers=self._headers(),
                )
            except httpx.HTTPError as exc:
                error = exc
                continue
            if response.status_code == 403:
                raise PermissionError("Invalid access token")
            try:
                response.raise_for_status()
            except httpx.HTTPStatusError as exc:
                error = exc
                continue
            return ((response.json().get("data") or {}).get("candles")) or []
        assert error is not None
        raise error

    def _wait_gap(self) -> None:
        with self._pace:
            gap = _GAP_S - (time.monotonic() - self._last)
            if self._last and gap > 0:
                time.sleep(gap)
            self._last = time.monotonic()

    def stream(self, tokens: list[int]) -> Iterator[dict[str, Any]]:
        from kiteconnect import KiteTicker

        pending: queue.Queue[dict[str, Any]] = queue.Queue()
        ticker = KiteTicker(self.api_key, self.access_token)

        def on_ticks(_ws: Any, ticks: list[dict[str, Any]]) -> None:
            for tick in ticks:
                pending.put(tick)

        def on_connect(ws: Any, _response: Any) -> None:
            ws.subscribe(tokens)
            ws.set_mode(ws.MODE_FULL, tokens)

        ticker.on_ticks = on_ticks
        ticker.on_connect = on_connect
        ticker.connect(threaded=True)
        try:
            while True:
                yield pending.get()
        finally:
            ticker.close()

    def _headers(self) -> dict[str, str]:
        return {
            "X-Kite-Version": "3",
            "Authorization": f"token {self.api_key}:{self.access_token}",
        }
