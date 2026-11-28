import asyncio
import tempfile
import unittest
from datetime import date
from pathlib import Path
from typing import Any

from client import Plant
from services.recorder import Archive
from uts.helpers import FakeBroker, collect, make_config

_RANGE = {"frequency": "1 minute", "start": "20240101", "end": "20240105"}


async def _run_to_the_end(plant: Plant) -> None:
    plant._prepare()
    plant._ensure_started()
    assert plant._producer is not None
    await plant._producer
    await plant._shutdown()


def _records(folder: Path) -> list[Path]:
    return sorted((folder / "records").glob("tpNseEquity_*_*.pq"))


class _DayOnlyBroker(FakeBroker):
    def chunk(self, token: int, interval: str, start: date, end: date) -> list[list[Any]]:
        if interval != "day":
            self.calls.append((interval, start, end))
            return []
        return super().chunk(token, interval, start, end)


class TestRecordThenReplay(unittest.TestCase):
    def setUp(self) -> None:
        holder = tempfile.TemporaryDirectory()
        self.addCleanup(holder.cleanup)
        self.folder = Path(holder.name)

    def test_recorded_dates_are_replayed_and_only_the_gaps_hit_the_broker(self) -> None:
        recording = make_config("HISTORICAL", values={"RECORD": "1", "TICKS": "SHUFFLE_OHLC", "TICKS_SEED": "1"}, **_RANGE)
        first = FakeBroker({date(2024, 1, 2), date(2024, 1, 3)})
        asyncio.run(_run_to_the_end(Plant(recording, self.folder, broker=first)))
        files = _records(self.folder)
        self.assertEqual([path.name[-11:-3] for path in files], ["20240102", "20240103"])
        archive = Archive(self.folder, recording)
        stored = Archive.read(files[0])
        self.assertEqual(sorted(stored[0]), ["close", "exchange", "high", "instrument", "low", "open", "time", "volume"])
        self.assertIsNotNone(archive.find(date(2024, 1, 2)))
        before = {path.name: path.read_bytes() for path in files}

        replay = make_config("HISTORICAL_AND_REPLAY", values={"TICKS": "SHUFFLE_OHLC", "RECORD": "1"}, **_RANGE)
        second = FakeBroker({date(2024, 1, 2), date(2024, 1, 3), date(2024, 1, 4)})
        frames = asyncio.run(collect(Plant(replay, self.folder, broker=second), {}))

        self.assertEqual([frame["type"] for frame in frames], ["bar", "bar", "tick", "tick", "tick", "tick", "end"])
        self.assertEqual([frame["time"][:10] for frame in frames[:2]], ["2024-01-02", "2024-01-03"])
        self.assertEqual(second.calls, [("minute", date(2024, 1, 1), date(2024, 1, 1)), ("minute", date(2024, 1, 4), date(2024, 1, 5))])
        after = _records(self.folder)
        self.assertEqual([path.name[-11:-3] for path in after], ["20240102", "20240103", "20240104"])
        for path in files:
            self.assertEqual(path.read_bytes(), before[path.name])

    def test_a_fully_recorded_range_makes_no_broker_call(self) -> None:
        recording = make_config("HISTORICAL", values={"RECORD": "1"}, **_RANGE)
        asyncio.run(_run_to_the_end(Plant(recording, self.folder, broker=FakeBroker({date(2024, 1, 2), date(2024, 1, 3)}))))
        replay = make_config("HISTORICAL_AND_REPLAY", **{**_RANGE, "start": "20240102", "end": "20240103"})

        class _Forbidden(FakeBroker):
            def chunk(self, token: int, interval: str, start: date, end: date) -> list[list[Any]]:
                raise AssertionError("the broker must not be called")

        frames = asyncio.run(collect(Plant(replay, self.folder, broker=_Forbidden(set())), {}))
        self.assertEqual([frame["type"] for frame in frames], ["bar", "bar", "end"])

    def test_the_same_run_twice_records_once(self) -> None:
        recording = make_config("HISTORICAL", values={"RECORD": "1"}, **_RANGE)
        broker = FakeBroker({date(2024, 1, 2)})
        asyncio.run(_run_to_the_end(Plant(recording, self.folder, broker=broker)))
        path = _records(self.folder)[0]
        before = path.read_bytes()
        asyncio.run(_run_to_the_end(Plant(recording, self.folder, broker=FakeBroker({date(2024, 1, 2)}))))
        self.assertEqual(_records(self.folder), [path])
        self.assertEqual(path.read_bytes(), before)
        self.assertFalse(Path(f"{path}.part").exists())

    def test_a_different_instrument_set_records_beside_it(self) -> None:
        one = make_config("HISTORICAL", values={"RECORD": "1"}, **_RANGE)
        asyncio.run(_run_to_the_end(Plant(one, self.folder, broker=FakeBroker({date(2024, 1, 2)}))))
        other = make_config("HISTORICAL", values={"RECORD": "1"}, instruments=["TCS"], **_RANGE)
        asyncio.run(_run_to_the_end(Plant(other, self.folder, broker=FakeBroker({date(2024, 1, 2)}, ("TCS",)))))
        self.assertEqual(len(_records(self.folder)), 2)
        mapping = (self.folder / "records" / "hashes.json").read_text(encoding="utf-8")
        self.assertIn("TCS", mapping)
        self.assertIn("RELIANCE", mapping)

    def test_dynamic_windows_that_fall_back_to_day_are_streamed_not_recorded(self) -> None:
        recording = make_config("HISTORICAL", values={"RECORD": "1"}, frequency="dynamic", start="20240101", end="20240105")
        broker = _DayOnlyBroker({date(2024, 1, 2)})
        plant = Plant(recording, self.folder, broker=broker)

        async def scenario() -> list[dict[str, Any]]:
            frames = await collect(plant, {})
            await plant._shutdown()
            return frames

        frames = asyncio.run(scenario())
        self.assertEqual([frame["type"] for frame in frames], ["bar", "end"])
        self.assertEqual(_records(self.folder), [])

    def test_the_part_directory_is_finalized_by_a_later_run(self) -> None:
        from services.recorder import BARS, Recorder
        from services.util import ist_now

        recording = make_config("HISTORICAL", values={"RECORD": "1"}, **_RANGE)
        stale = Recorder(self.folder, recording, BARS, now=lambda: ist_now().replace(year=2024, month=1, day=2, hour=11))
        stale.add([{"instrument": "RELIANCE", "exchange": "NSE", "time": "2024-01-02T10:00:00+05:30", "open": "1.00", "high": "1.00", "low": "1.00", "close": "1.00", "volume": "1"}])
        stale.close()
        self.assertEqual(_records(self.folder), [])
        asyncio.run(_run_to_the_end(Plant(recording, self.folder, broker=FakeBroker(set()))))
        self.assertEqual([path.name[-11:-3] for path in _records(self.folder)], ["20240102"])
