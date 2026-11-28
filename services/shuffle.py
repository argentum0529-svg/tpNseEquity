import random
from datetime import datetime, timedelta

from services.util import SESSION_CLOSE, SESSION_OPEN, Frequency, Row, format_ist, kite_time, row_date

_SLOTS = 4
_PRICES = ("open", "high", "low", "close")


class OhlcShuffler:
    """Turns one bar into four price rows, with open/high/low/close played in a random order.

    The bar's span is cut in four equal slots and each slot starts one row. A daily bar spans the
    NSE session (09:15 to 15:30 IST). Volume is split across the four rows and carried as a
    running total per instrument and day.
    """

    def __init__(self, seed: int | None = None) -> None:
        self.seed = random.SystemRandom().randrange(2**32) if seed is None else seed
        self._rng = random.Random(self.seed)
        self._running: dict[tuple[str, str], int] = {}

    def ticks(self, bar: Row, interval: str) -> list[Row]:
        start, span = _span(bar, interval)
        slot = span / _SLOTS
        order = list(_PRICES)
        self._rng.shuffle(order)
        volume = int(float(bar.get("volume") or 0))
        share, rest = divmod(volume, _SLOTS)
        key = (str(bar["instrument"]), str(row_date(bar)))
        total = self._running.get(key, 0)
        rows: list[Row] = []
        for index, name in enumerate(order):
            quantity = share + (rest if index == _SLOTS - 1 else 0)
            total += quantity
            rows.append(
                {
                    "instrument": bar["instrument"],
                    "exchange": bar["exchange"],
                    "time": format_ist(start + slot * index, micros=True),
                    "price": bar[name],
                    "quantity": str(quantity),
                    "volume": str(total),
                }
            )
        self._running[key] = total
        return rows


def _span(bar: Row, interval: str) -> tuple[datetime, timedelta]:
    moment = kite_time(str(bar["time"]))
    if interval in Frequency.MINUTES:
        return moment, timedelta(minutes=Frequency.MINUTES[interval])
    opened = moment.replace(hour=SESSION_OPEN[0], minute=SESSION_OPEN[1], second=0, microsecond=0)
    closed = moment.replace(hour=SESSION_CLOSE[0], minute=SESSION_CLOSE[1], second=0, microsecond=0)
    return opened, closed - opened
