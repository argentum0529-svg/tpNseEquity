import json
from collections.abc import Iterator
from dataclasses import dataclass
from datetime import date, datetime, timedelta, timezone
from decimal import Decimal
from typing import Any

EARLIEST = date(2005, 1, 1)
DATE_FORMAT = "%Y%m%d"
_FINEST = ("minute", "5minute", "15minute", "day")
_IST = timezone(timedelta(hours=5, minutes=30))
SESSION_OPEN = (9, 15)
SESSION_CLOSE = (15, 30)

Row = dict[str, Any]
Candle = list[Any]


class Frequency:
    _TABLE: dict[str, tuple[str | None, int | None]] = {
        "1 minute": ("minute", 60),
        "5 minute": ("5minute", 100),
        "15 minutes": ("15minute", 100),
        "day": ("day", 2000),
        "dynamic": (None, None),
    }
    INTRADAY = ("minute", "5minute", "15minute")
    MINUTES = {"minute": 1, "5minute": 5, "15minute": 15}

    def __init__(self, name: str, interval: str | None, chunk_days: int | None) -> None:
        self.name = name
        self.interval = interval
        self.chunk_days = chunk_days
        self.dynamic = interval is None

    @classmethod
    def parse(cls, name: str) -> "Frequency":
        if name not in cls._TABLE:
            raise ValueError(f"unknown frequency {name}")
        interval, chunk_days = cls._TABLE[name]
        return cls(name, interval, chunk_days)

    @property
    def intraday(self) -> bool:
        return self.interval in self.INTRADAY

    @classmethod
    def is_intraday(cls, interval: str | None) -> bool:
        return interval in cls.INTRADAY


class Window:
    def __init__(self, start: date, end: date) -> None:
        self.start = start if start >= EARLIEST else EARLIEST
        self.end = end

    @classmethod
    def parse(cls, start: object, end: object | None) -> "Window":
        return cls(as_date(start), as_date(end) if end not in (None, "") else date.today())


def as_date(value: object) -> date:
    """Read a date. YYYYMMDD is canonical; ISO text and yaml date values are still accepted."""
    if isinstance(value, datetime):
        return value.date()
    if isinstance(value, date):
        return value
    text = str(value).strip()
    if len(text) == 8 and text.isdigit():
        return datetime.strptime(text, DATE_FORMAT).date()
    text = text[:-1] + "+00:00" if text.endswith("Z") else text
    return datetime.fromisoformat(text).date()


def date_text(value: date) -> str:
    return value.strftime(DATE_FORMAT)


def row_date(row: Row) -> date:
    """The IST trading date of a row, from the first ten characters of its ISO time."""
    return date.fromisoformat(str(row["time"])[:10])


def iter_chunks(start: date, end: date, max_days: int) -> Iterator[tuple[date, date]]:
    cursor = start
    span = max(int(max_days), 1)
    while cursor <= end:
        chunk_end = min(cursor + timedelta(days=span - 1), end)
        yield cursor, chunk_end
        cursor = chunk_end + timedelta(days=1)


class CandleParser:
    def bar(self, candle: Candle, instrument: str, exchange: str) -> Row:
        return {
            "instrument": instrument,
            "exchange": exchange,
            "time": format_ist(kite_time(str(candle[0]))),
            "open": _money(candle[1]),
            "high": _money(candle[2]),
            "low": _money(candle[3]),
            "close": _money(candle[4]),
            "volume": _volume(candle[5]),
        }


def kite_time(value: str) -> datetime:
    text = value
    if len(text) >= 5 and text[-5] in "+-" and text[-3] != ":":
        text = f"{text[:-2]}:{text[-2:]}"
    parsed = datetime.fromisoformat(text)
    if parsed.tzinfo is None:
        parsed = parsed.replace(tzinfo=_IST)
    return parsed


def candle_date(candle: Candle) -> date:
    return kite_time(str(candle[0])).date()


def ist_now() -> datetime:
    return datetime.now(_IST)


_WALK_DAYS = 60


class DynamicRange:
    def iter_windows(
        self, broker: Any, token: int, start: date, end: date
    ) -> Iterator[tuple[str, list[Candle]]]:
        cursor = start
        while cursor <= end:
            window_end = min(cursor + timedelta(days=_WALK_DAYS - 1), end)
            yield from self._cover(broker, token, cursor, window_end, _FINEST)
            cursor = window_end + timedelta(days=1)

    def _cover(
        self, broker: Any, token: int, start: date, end: date, intervals: tuple[str, ...]
    ) -> Iterator[tuple[str, list[Candle]]]:
        if start > end:
            return
        for index, interval in enumerate(intervals):
            candles = [
                candle
                for candle in broker.chunk(token, interval, start, end)
                if start <= candle_date(candle) <= end
            ]
            if not candles:
                continue
            first = candle_date(candles[0])
            if first > start:
                yield from self._cover(broker, token, start, first - timedelta(days=1), intervals[index + 1 :])
            yield interval, [candle for candle in candles if candle_date(candle) >= first]
            return


class TickParser:
    def row(self, tick: dict[str, Any], instrument: str, exchange: str) -> Row:
        moment = tick.get("exchange_timestamp") or datetime.now(timezone.utc)
        if not isinstance(moment, datetime):
            moment = kite_time(str(moment))
        parsed: Row = {
            "instrument": instrument,
            "exchange": exchange,
            "time": format_ist(moment, micros=True),
            "price": _money(tick.get("last_price", 0)),
            "quantity": _volume(tick.get("last_traded_quantity", 0)),
            "volume": _volume(tick.get("volume_traded", 0)),
        }
        if tick.get("average_traded_price") is not None:
            parsed["average_price"] = _money(tick["average_traded_price"])
        depth = _depth(tick.get("depth"))
        if depth is not None:
            parsed["depth"] = depth
        return parsed


def format_ist(moment: datetime, micros: bool = False) -> str:
    if moment.tzinfo is None:
        moment = moment.astimezone()
    local = moment.astimezone(_IST)
    pattern = "%Y-%m-%dT%H:%M:%S.%f" if micros else "%Y-%m-%dT%H:%M:%S"
    offset = local.strftime("%z")
    return local.strftime(pattern) + f"{offset[:3]}:{offset[3:]}"


def _depth(depth: object) -> dict[str, list[dict[str, str]]] | None:
    if not isinstance(depth, dict):
        return None
    parsed: dict[str, list[dict[str, str]]] = {}
    for side in ("buy", "sell"):
        levels = depth.get(side) or []
        parsed[side] = [
            {
                "quantity": _volume(level.get("quantity", 0)),
                "price": _money(level.get("price", 0)),
                "orders": _volume(level.get("orders", 0)),
            }
            for level in levels
            if isinstance(level, dict)
        ]
    return parsed


@dataclass(frozen=True)
class Subscribe:
    identifier: str
    config: dict[str, Any]


class FrameError(ValueError):
    pass


class Frame:
    @staticmethod
    def parse(raw: str) -> Subscribe:
        try:
            data = json.loads(raw)
        except json.JSONDecodeError as exc:
            raise FrameError("frame is not json") from exc
        if not isinstance(data, dict) or data.get("type") != "subscribe":
            raise FrameError("expected subscribe")
        identifier = data.get("identifier")
        config = data.get("config")
        if not identifier or not isinstance(identifier, str) or not isinstance(config, dict):
            raise FrameError("subscribe requires identifier and config")
        return Subscribe(identifier=identifier, config=dict(config))

    @staticmethod
    def bar(row: Row) -> str:
        return json.dumps({"type": "bar", **row})

    @staticmethod
    def tick(row: Row) -> str:
        return json.dumps({"type": "tick", **row})

    @staticmethod
    def end() -> str:
        return json.dumps({"type": "end"})

    @staticmethod
    def error(reason: str) -> str:
        return json.dumps({"type": "error", "reason": reason})


def _money(value: object) -> str:
    return f"{Decimal(str(value)):.2f}"


def _volume(value: object) -> str:
    number = Decimal(str(value))
    if number == number.to_integral():
        return str(int(number))
    return format(number, "f")
