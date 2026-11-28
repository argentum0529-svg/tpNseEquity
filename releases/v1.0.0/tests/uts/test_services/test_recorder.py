import json
import re
import tempfile
import unittest
from datetime import date, datetime, timedelta, timezone
from pathlib import Path
from typing import Any

import pyarrow.parquet as pq

from services.recorder import (
    BARS,
    TICKS,
    Archive,
    Recorder,
    canonical,
    config_hash,
    day_over,
    file_name,
)

_IST = timezone(timedelta(hours=5, minutes=30))
_CONFIG = {"exchange": "NSE", "frequency": "1 minute", "instruments": ["TCS", "RELIANCE"]}


def _at(day: int, hour: int = 10, minute: int = 0) -> datetime:
    return datetime(2024, 1, day, hour, minute, tzinfo=_IST)


def _bar(day: int, minute: int = 0, instrument: str = "RELIANCE") -> dict[str, str]:
    return {
        "instrument": instrument,
        "exchange": "NSE",
        "time": f"2024-01-{day:02d}T10:{minute:02d}:00+05:30",
        "open": "1.00",
        "high": "2.00",
        "low": "0.50",
        "close": "1.50",
        "volume": "10",
    }


def _tick(day: int, second: int = 0) -> dict[str, Any]:
    return {
        "instrument": "RELIANCE",
        "exchange": "NSE",
        "time": f"2024-01-{day:02d}T10:00:{second:02d}.000000+05:30",
        "price": "100.50",
        "quantity": "2",
        "volume": "1000",
        "average_price": "100.25",
        "depth": {"buy": [{"quantity": "10", "price": "100.40", "orders": "1"}], "sell": []},
    }


class _Folder(unittest.TestCase):
    def setUp(self) -> None:
        holder = tempfile.TemporaryDirectory()
        self.addCleanup(holder.cleanup)
        self.folder = Path(holder.name)

    def recorder(self, now: datetime, kind: str = BARS) -> Recorder:
        return Recorder(self.folder, _CONFIG, kind, now=lambda: now)


class TestConfigHash(unittest.TestCase):
    def test_is_short_stable_and_made_of_a_to_z_and_2_to_7(self) -> None:
        digest = config_hash(canonical("NSE", "1 minute", ["TCS", "RELIANCE"], BARS))
        self.assertEqual(len(digest), 8)
        self.assertRegex(digest, r"^[a-z2-7]{8}$")
        self.assertEqual(digest, config_hash(canonical("nse", "1 minute", ["RELIANCE", "TCS"], BARS)))

    def test_changes_with_instruments_frequency_and_kind(self) -> None:
        base = config_hash(canonical("NSE", "1 minute", ["TCS"], BARS))
        self.assertNotEqual(base, config_hash(canonical("NSE", "1 minute", ["TCS", "INFY"], BARS)))
        self.assertNotEqual(base, config_hash(canonical("NSE", "5 minute", ["TCS"], BARS)))
        self.assertNotEqual(base, config_hash(canonical("NSE", "1 minute", ["TCS"], TICKS)))

    def test_ticks_do_not_depend_on_the_frequency(self) -> None:
        self.assertEqual(
            config_hash(canonical("NSE", "1 minute", ["TCS"], TICKS)),
            config_hash(canonical("NSE", "day", ["TCS"], TICKS)),
        )


class TestFileName(unittest.TestCase):
    def test_has_the_hash_and_yyyymmdd(self) -> None:
        self.assertEqual(file_name("abcd2345", date(2024, 1, 2)), "tpNseEquity_abcd2345_20240102.pq")


class TestDayOver(unittest.TestCase):
    def test_a_past_day_is_over_and_today_only_after_the_close(self) -> None:
        self.assertTrue(day_over(date(2024, 1, 1), _at(2)))
        self.assertFalse(day_over(date(2024, 1, 2), _at(2, 15, 29)))
        self.assertTrue(day_over(date(2024, 1, 2), _at(2, 15, 30)))
        self.assertFalse(day_over(date(2024, 1, 3), _at(2, 18)))


class TestRecorder(_Folder):
    def test_register_writes_the_hash_mapping(self) -> None:
        recorder = self.recorder(_at(10))
        recorder.register()
        recorder.register()
        mapping = json.loads((self.folder / "records" / "hashes.json").read_text(encoding="utf-8"))
        self.assertEqual(mapping, {recorder.hash: recorder.config})
        self.assertEqual(mapping[recorder.hash]["instruments"], ["RELIANCE", "TCS"])

    def test_register_refuses_a_hash_with_another_config(self) -> None:
        recorder = self.recorder(_at(10))
        recorder.register()
        path = self.folder / "records" / "hashes.json"
        path.write_text(json.dumps({recorder.hash: {"kind": "other"}}), encoding="utf-8")
        with self.assertRaises(ValueError):
            recorder.register()

    def test_a_finished_day_becomes_one_named_file(self) -> None:
        recorder = self.recorder(_at(10))
        recorder.add([_bar(2, 0), _bar(2, 1), _bar(3, 0)])
        self.assertEqual(recorder.finalize_ready(), [date(2024, 1, 2), date(2024, 1, 3)])
        for day, count in ((2, 2), (3, 1)):
            path = self.folder / "records" / f"tpNseEquity_{recorder.hash}_202401{day:02d}.pq"
            self.assertEqual(pq.read_table(path).num_rows, count)
            self.assertFalse(Path(f"{path}.part").exists())
        self.assertEqual(pq.read_table(recorder.final_path(date(2024, 1, 2))).column_names[:3], ["instrument", "exchange", "time"])

    def test_today_stays_in_the_part_directory_until_the_close(self) -> None:
        recorder = self.recorder(_at(2, 11))
        recorder.add([_bar(2, 0)])
        self.assertEqual(recorder.finalize_ready(), [])
        self.assertTrue((recorder.part_path(date(2024, 1, 2)) / "0001.pq").is_file())
        self.assertFalse(recorder.final_path(date(2024, 1, 2)).exists())

    def test_a_bounce_continues_the_part_directory(self) -> None:
        first = self.recorder(_at(2, 11))
        first.add([_tick(2, 1), _tick(2, 2)])
        first.close()
        second = self.recorder(_at(2, 12))
        second.add([_tick(2, 3)])
        second.close()
        part = second.part_path(date(2024, 1, 2))
        self.assertEqual([item.name for item in sorted(part.glob("*.pq"))], ["0001.pq", "0002.pq"])
        late = self.recorder(_at(2, 16))
        late.close()
        table = pq.read_table(late.final_path(date(2024, 1, 2)))
        self.assertEqual(table.num_rows, 3)
        self.assertFalse(part.exists())

    def test_ticks_are_not_deduplicated_and_bars_are(self) -> None:
        ticks = self.recorder(_at(10), TICKS)
        ticks.add([_tick(2, 1), _tick(2, 1)])
        ticks.close()
        self.assertEqual(pq.read_table(ticks.final_path(date(2024, 1, 2))).num_rows, 2)
        bars = self.recorder(_at(10), BARS)
        bars.add([_bar(2, 0)])
        bars.flush()
        again = self.recorder(_at(10), BARS)
        again.add([_bar(2, 0), _bar(2, 1)])
        again.close()
        self.assertEqual(pq.read_table(again.final_path(date(2024, 1, 2))).num_rows, 2)

    def test_an_existing_file_is_never_recorded_again(self) -> None:
        recorder = self.recorder(_at(10))
        recorder.add([_bar(2, 0)])
        recorder.close()
        path = recorder.final_path(date(2024, 1, 2))
        before = path.read_bytes()
        again = self.recorder(_at(10))
        again.add([_bar(2, 5), _bar(2, 6)])
        again.close()
        self.assertEqual(path.read_bytes(), before)
        self.assertFalse(again.part_path(date(2024, 1, 2)).exists())

    def test_other_configs_get_their_own_files(self) -> None:
        one = self.recorder(_at(10))
        one.add([_bar(2)])
        one.close()
        other = Recorder(self.folder, {**_CONFIG, "instruments": ["INFY"]}, BARS, now=lambda: _at(10))
        other.add([_bar(2, instrument="INFY")])
        other.close()
        self.assertNotEqual(one.final_path(date(2024, 1, 2)), other.final_path(date(2024, 1, 2)))
        self.assertTrue(one.final_path(date(2024, 1, 2)).is_file())
        self.assertTrue(other.final_path(date(2024, 1, 2)).is_file())

    def test_a_stale_part_is_finalized_on_start(self) -> None:
        old = self.recorder(_at(2, 11))
        old.add([_bar(2, 0)])
        old.flush()
        fresh = self.recorder(_at(3, 9))
        self.assertEqual(fresh.finalize_ready(), [date(2024, 1, 2)])
        self.assertTrue(fresh.final_path(date(2024, 1, 2)).is_file())

    def test_a_date_rollover_finalizes_the_earlier_day(self) -> None:
        recorder = self.recorder(_at(3, 10))
        recorder.add([_tick(2, 1)])
        self.assertFalse(recorder.final_path(date(2024, 1, 2)).exists())
        recorder.add([_tick(3, 1)])
        self.assertTrue(recorder.final_path(date(2024, 1, 2)).is_file())
        self.assertFalse(recorder.final_path(date(2024, 1, 3)).exists())

    def test_nothing_is_created_when_nothing_is_recorded(self) -> None:
        recorder = self.recorder(_at(10))
        recorder.close()
        self.assertFalse((self.folder / "records").exists())


class TestArchive(_Folder):
    def test_finds_and_reads_what_was_recorded(self) -> None:
        recorder = self.recorder(_at(10), TICKS)
        recorder.add([_tick(2, 1)])
        recorder.close()
        archive = Archive(self.folder, _CONFIG)
        path = archive.find(date(2024, 1, 2))
        self.assertIsNotNone(path)
        assert path is not None
        self.assertRegex(path.name, r"^tpNseEquity_[a-z2-7]{8}_20240102\.pq$")
        rows = Archive.read(path)
        self.assertEqual(rows[0]["price"], "100.50")
        self.assertEqual(rows[0]["depth"]["buy"][0]["price"], "100.40")
        self.assertIsNone(archive.find(date(2024, 1, 3)))

    def test_bars_come_back_as_stored(self) -> None:
        recorder = self.recorder(_at(10), BARS)
        recorder.add([_bar(2, 0)])
        recorder.close()
        archive = Archive(self.folder, _CONFIG)
        path = archive.find(date(2024, 1, 2))
        assert path is not None
        self.assertEqual(Archive.read(path), [_bar(2, 0)])

    def test_another_instrument_set_does_not_match(self) -> None:
        recorder = self.recorder(_at(10), BARS)
        recorder.add([_bar(2, 0)])
        recorder.close()
        other = Archive(self.folder, {**_CONFIG, "instruments": ["INFY"]})
        self.assertIsNone(other.find(date(2024, 1, 2)))
        self.assertTrue(re.match(r"^[a-z2-7]{8}$", recorder.hash))
