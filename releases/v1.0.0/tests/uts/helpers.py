import asyncio
import json
from datetime import date
from pathlib import Path
from typing import Any

from websockets.asyncio.client import connect
from websockets.asyncio.server import serve

from core.config import resolve


def make_config(run_mode: str = "HISTORICAL", values: dict[str, str] | None = None, **document: Any) -> dict[str, Any]:
    base: dict[str, Any] = {
        "ip": "127.0.0.1",
        "port": 0,
        "frequency": "day",
        "instruments": ["RELIANCE"],
        "exchange": "NSE",
        "start": "20240101",
        "data_stream_frequency": 0,
        "run_mode": run_mode,
    }
    extra = values or {}
    if "TICKS" in extra:
        base["ticks"] = extra["TICKS"]
    if "TICKS_SEED" in extra:
        base["ticks_seed"] = extra["TICKS_SEED"]
    if "RECORD" in extra:
        base["record"] = extra["RECORD"]
    base.update(document)
    config = resolve(base, Path("."))
    config.pop("logs_dir", None)
    config.pop("records_dir", None)
    return config


def bar(day: int, instrument: str = "RELIANCE", hour: int = 10, minute: int = 0, close: str = "104.00") -> dict[str, str]:
    return {
        "instrument": instrument,
        "exchange": "NSE",
        "time": f"2024-01-{day:02d}T{hour:02d}:{minute:02d}:00+05:30",
        "open": "100.00",
        "high": "105.00",
        "low": "99.00",
        "close": close,
        "volume": "1000",
    }


class FakeBroker:
    """Answers candle requests from a fixed set of days and remembers every request."""

    def __init__(self, days: set[date], instruments: tuple[str, ...] = ("RELIANCE",)) -> None:
        self.days = days
        self.calls: list[tuple[str, date, date]] = []
        self.tokens = {name: index + 1 for index, name in enumerate(instruments)}

    def token_for(self, symbol: str) -> int:
        return self.tokens[symbol]

    def chunk(self, token: int, interval: str, start: date, end: date) -> list[list[Any]]:
        self.calls.append((interval, start, end))
        return [
            [f"{day.isoformat()}T10:00:00+0530", 100 + token, 105, 99, 104 + token, 1000]
            for day in sorted(self.days)
            if start <= day <= end
        ]


async def collect(plant: Any, subscribe: dict[str, Any], count: int | None = None) -> list[dict[str, Any]]:
    """Connect to a plant on a free port and read frames until `end`, an error, or `count` frames."""
    server = await serve(plant.handle, "127.0.0.1", 0)
    port = server.sockets[0].getsockname()[1]
    frames: list[dict[str, Any]] = []
    try:
        async with connect(f"ws://127.0.0.1:{port}") as socket:
            await socket.send(json.dumps({"type": "subscribe", "identifier": "t", "config": subscribe}))
            while True:
                frame = json.loads(await asyncio.wait_for(socket.recv(), 5))
                frames.append(frame)
                if frame["type"] in ("end", "error") or (count is not None and len(frames) >= count):
                    break
    finally:
        server.close()
        await server.wait_closed()
    return frames
