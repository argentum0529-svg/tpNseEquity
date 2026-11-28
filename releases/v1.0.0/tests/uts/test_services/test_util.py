import unittest
from datetime import date, datetime, timezone
from typing import Any

from services.util import (
    CandleParser,
    DynamicRange,
    Frequency,
    TickParser,
    Window,
    as_date,
    date_text,
    row_date,
)


class TestWindow(unittest.TestCase):
    def test_window_clamps_to_2005(self) -> None:
        early = Window(date(2000, 1, 1), date(2006, 1, 1))
        self.assertEqual(early.start, date(2005, 1, 1))
        later = Window(date(2024, 1, 2), date(2024, 1, 5))
        self.assertEqual(later.start, date(2024, 1, 2))

    def test_parse_reads_yyyymmdd(self) -> None:
        window = Window.parse("20240102", "20240105")
        self.assertEqual((window.start, window.end), (date(2024, 1, 2), date(2024, 1, 5)))


class TestAsDate(unittest.TestCase):
    def test_all_accepted_forms(self) -> None:
        for value in ("20240102", 20240102, "2024-01-02", "2024-01-02T00:00:00Z", date(2024, 1, 2), datetime(2024, 1, 2, 5)):
            self.assertEqual(as_date(value), date(2024, 1, 2), value)

    def test_bad_value_is_an_error(self) -> None:
        with self.assertRaises(ValueError):
            as_date("20241301")


class TestDateText(unittest.TestCase):
    def test_is_yyyymmdd(self) -> None:
        self.assertEqual(date_text(date(2024, 1, 2)), "20240102")


class TestRowDate(unittest.TestCase):
    def test_uses_the_ist_date_in_the_time(self) -> None:
        self.assertEqual(row_date({"time": "2024-01-02T23:59:59+05:30"}), date(2024, 1, 2))


class TestFrequency(unittest.TestCase):
    def test_frequency_names(self) -> None:
        self.assertEqual(Frequency.parse("1 minute").interval, "minute")
        self.assertEqual(Frequency.parse("5 minute").chunk_days, 100)
        self.assertEqual(Frequency.parse("15 minutes").interval, "15minute")
        self.assertEqual(Frequency.parse("day").chunk_days, 2000)
        self.assertTrue(Frequency.parse("dynamic").dynamic)
        with self.assertRaises(ValueError):
            Frequency.parse("2 minute")

    def test_intraday_flags(self) -> None:
        self.assertTrue(Frequency.parse("1 minute").intraday)
        self.assertTrue(Frequency.parse("15 minutes").intraday)
        self.assertFalse(Frequency.parse("day").intraday)
        self.assertFalse(Frequency.parse("dynamic").intraday)
        self.assertTrue(Frequency.is_intraday("5minute"))
        self.assertFalse(Frequency.is_intraday("day"))


class TestCandleParser(unittest.TestCase):
    def test_keeps_ist_and_two_places(self) -> None:
        row = CandleParser().bar(["2024-01-01T00:00:00+0530", 100.5, 105, 99, 104, 1000], "RELIANCE", "NSE")
        self.assertEqual(row["time"], "2024-01-01T00:00:00+05:30")
        self.assertEqual(
            [row[name] for name in ("open", "high", "low", "close", "volume")],
            ["100.50", "105.00", "99.00", "104.00", "1000"],
        )


class _FakeBroker:
    def __init__(self, cutoff: date) -> None:
        self.cutoff = cutoff
        self.spans: list[int] = []

    def chunk(self, token: int, interval: str, start: date, end: date) -> list[list[Any]]:
        self.spans.append((end - start).days)
        if interval == "minute" and start <= self.cutoff <= end:
            return [[f"{self.cutoff.isoformat()}T10:00:00+0530", 1, 1, 1, 1, 1]]
        if interval == "day" and start < self.cutoff:
            return [[f"{start.isoformat()}T15:30:00+0530", 2, 2, 2, 2, 2]]
        return []


class TestDynamicRange(unittest.TestCase):
    def test_walks_a_chunk_at_a_time_and_names_the_interval(self) -> None:
        broker = _FakeBroker(date(2024, 1, 1))
        names = [name for name, _rows in DynamicRange().iter_windows(broker, 1, date(2005, 1, 1), date(2024, 1, 5))]
        self.assertEqual(names[0], "day")
        self.assertIn("minute", names)
        self.assertLessEqual(max(broker.spans), 59)


class TestTickParser(unittest.TestCase):
    def test_keeps_the_trade_and_the_book(self) -> None:
        moment = datetime(2024, 1, 2, 10, 0, 1, tzinfo=timezone.utc)
        row = TickParser().row(
            {
                "last_price": 100.5,
                "last_traded_quantity": 2,
                "volume_traded": 1000,
                "average_traded_price": 100.25,
                "exchange_timestamp": moment,
                "ohlc": {"open": 99},
                "depth": {
                    "buy": [{"quantity": 10, "price": 100.4, "orders": 1}],
                    "sell": [{"quantity": 8, "price": 100.6, "orders": 2}],
                },
            },
            "RELIANCE",
            "NSE",
        )
        self.assertEqual(row["time"], "2024-01-02T15:30:01.000000+05:30")
        self.assertEqual((row["price"], row["quantity"], row["volume"]), ("100.50", "2", "1000"))
        self.assertEqual(row["average_price"], "100.25")
        self.assertEqual(row["depth"]["buy"][0], {"quantity": "10", "price": "100.40", "orders": "1"})
        self.assertEqual(row["depth"]["sell"][0], {"quantity": "8", "price": "100.60", "orders": "2"})
        self.assertNotIn("ohlc", row)
