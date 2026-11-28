import unittest
from datetime import datetime

from services.shuffle import OhlcShuffler
from services.util import kite_time


def _bar(time: str = "2024-01-02T10:00:00+05:30", volume: str = "1003") -> dict[str, str]:
    return {
        "instrument": "RELIANCE",
        "exchange": "NSE",
        "time": time,
        "open": "100.00",
        "high": "105.00",
        "low": "99.00",
        "close": "104.00",
        "volume": volume,
    }


def _moments(rows: list[dict[str, str]]) -> list[datetime]:
    return [kite_time(row["time"]) for row in rows]


class TestOhlcShuffler(unittest.TestCase):
    def test_four_rows_use_each_price_once(self) -> None:
        rows = OhlcShuffler(1).ticks(_bar(), "minute")
        self.assertEqual(len(rows), 4)
        self.assertEqual(sorted(row["price"] for row in rows), ["100.00", "104.00", "105.00", "99.00"])
        self.assertTrue(all(row["instrument"] == "RELIANCE" and row["exchange"] == "NSE" for row in rows))

    def test_a_minute_bar_is_cut_into_fifteen_second_slots(self) -> None:
        rows = OhlcShuffler(1).ticks(_bar(), "minute")
        start = kite_time("2024-01-02T10:00:00+05:30")
        self.assertEqual([(moment - start).total_seconds() for moment in _moments(rows)], [0, 15, 30, 45])

    def test_five_and_fifteen_minute_bars_divide_by_four(self) -> None:
        five = _moments(OhlcShuffler(1).ticks(_bar(), "5minute"))
        self.assertEqual((five[1] - five[0]).total_seconds(), 75)
        fifteen = _moments(OhlcShuffler(1).ticks(_bar(), "15minute"))
        self.assertEqual((fifteen[1] - fifteen[0]).total_seconds(), 225)

    def test_a_daily_bar_spans_the_session(self) -> None:
        rows = OhlcShuffler(1).ticks(_bar("2024-01-02T00:00:00+05:30"), "day")
        moments = _moments(rows)
        self.assertEqual(moments[0], kite_time("2024-01-02T09:15:00+05:30"))
        self.assertEqual([(b - a).total_seconds() for a, b in zip(moments, moments[1:])], [5625, 5625, 5625])
        self.assertLess(moments[-1], kite_time("2024-01-02T15:30:00+05:30"))

    def test_the_same_seed_gives_the_same_order(self) -> None:
        one = [OhlcShuffler(5).ticks(_bar(), "minute") for _ in range(2)]
        self.assertEqual(one[0], one[1])
        orders = {tuple(row["price"] for row in OhlcShuffler(seed).ticks(_bar(), "minute")) for seed in range(30)}
        self.assertGreater(len(orders), 1)

    def test_a_missing_seed_is_chosen_and_kept(self) -> None:
        shuffler = OhlcShuffler()
        self.assertIsInstance(shuffler.seed, int)

    def test_volume_is_split_and_runs_on_within_the_day(self) -> None:
        shuffler = OhlcShuffler(1)
        first = shuffler.ticks(_bar(), "minute")
        self.assertEqual([row["quantity"] for row in first], ["250", "250", "250", "253"])
        self.assertEqual([row["volume"] for row in first], ["250", "500", "750", "1003"])
        second = shuffler.ticks(_bar("2024-01-02T10:01:00+05:30", "4"), "minute")
        self.assertEqual(second[-1]["volume"], "1007")
        next_day = shuffler.ticks(_bar("2024-01-03T10:00:00+05:30", "4"), "minute")
        self.assertEqual(next_day[-1]["volume"], "4")
