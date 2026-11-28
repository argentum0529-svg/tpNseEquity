import unittest
from datetime import date
from typing import Any
from unittest import mock

import httpx

from services.broker import ZerodhaBroker


class _Response:
    def __init__(self, status: int, candles: list[Any] | None = None) -> None:
        self.status_code = status
        self._candles = candles or []

    def raise_for_status(self) -> None:
        if self.status_code >= 400:
            request = httpx.Request("GET", "https://api.kite.trade")
            raise httpx.HTTPStatusError("bad", request=request, response=httpx.Response(self.status_code))

    def json(self) -> dict[str, Any]:
        return {"data": {"candles": self._candles}}


class TestZerodhaBroker(unittest.TestCase):
    def test_parse_instruments_maps_the_symbol(self) -> None:
        text = "instrument_token,tradingsymbol\n738561,RELIANCE\n"
        self.assertEqual(ZerodhaBroker.parse_instruments(text), {"RELIANCE": 738561})

    @mock.patch("services.broker._GAP_S", 0)
    def test__fetch_chunk_retries_then_returns(self) -> None:
        class Client:
            def __init__(self) -> None:
                self.calls = 0

            def get(self, *_args: Any, **_kwargs: Any) -> _Response:
                self.calls += 1
                if self.calls == 1:
                    raise httpx.ConnectError("down")
                return _Response(200, [["2024-01-02", 1, 1, 1, 1, 1]])

        client = Client()
        candles = ZerodhaBroker("k", "t")._fetch_chunk(client, 1, "day", date(2024, 1, 1), date(2024, 1, 2))  # type: ignore[arg-type]
        self.assertEqual(client.calls, 2)
        self.assertEqual(candles, [["2024-01-02", 1, 1, 1, 1, 1]])

    @mock.patch("services.broker._GAP_S", 0)
    def test__fetch_chunk_does_not_retry_forbidden(self) -> None:
        class Client:
            def __init__(self) -> None:
                self.calls = 0

            def get(self, *_args: Any, **_kwargs: Any) -> _Response:
                self.calls += 1
                return _Response(403)

        client = Client()
        with self.assertRaises(PermissionError):
            ZerodhaBroker("k", "t")._fetch_chunk(client, 1, "day", date(2024, 1, 1), date(2024, 1, 2))  # type: ignore[arg-type]
        self.assertEqual(client.calls, 1)

    @mock.patch("services.broker._GAP_S", 0)
    def test_iter_history_requests_the_next_chunk_only_when_pulled(self) -> None:
        holder: dict[str, Any] = {}

        class Client:
            def __init__(self, *_args: Any, **_kwargs: Any) -> None:
                self.calls: list[str] = []
                holder["client"] = self

            def __enter__(self) -> "Client":
                return self

            def __exit__(self, *_args: Any) -> None:
                return None

            def get(self, _url: str, params: dict[str, str] | None = None, headers: Any = None) -> _Response:
                assert params is not None
                self.calls.append(params["from"])
                return _Response(200, [[params["from"], 1, 1, 1, 1, 1]])

        with mock.patch("services.broker.httpx.Client", Client):
            chunks = ZerodhaBroker("k", "t").iter_history(1, "minute", date(2024, 1, 1), date(2024, 5, 1))
            first = next(chunks)
            self.assertEqual(len(holder["client"].calls), 1)
            self.assertEqual(first[0][0], "2024-01-01 00:00:00")
            next(chunks)
            self.assertEqual(len(holder["client"].calls), 2)
            chunks.close()  # type: ignore[attr-defined]
