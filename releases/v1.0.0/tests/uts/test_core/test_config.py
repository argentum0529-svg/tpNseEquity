import tempfile
import unittest
from pathlib import Path

from core.config import for_subscriber, load, resolve

_DOC = {
    "ip": "127.0.0.1",
    "port": 7001,
    "frequency": "1 minute",
    "instruments": ["RELIANCE", "TCS"],
    "exchange": "NSE",
    "start": "2005-01-01",
    "run_mode": "HISTORICAL",
}


def _resolve(document: dict, folder: Path | None = None) -> dict:
    return resolve(document, folder or Path("."))


class TestResolve(unittest.TestCase):
    def test_run_mode_is_required_and_checked(self) -> None:
        missing = {key: value for key, value in _DOC.items() if key != "run_mode"}
        with self.assertRaisesRegex(ValueError, "run_mode"):
            _resolve(missing)
        with self.assertRaisesRegex(ValueError, "run_mode"):
            _resolve({**_DOC, "run_mode": "FAST"})

    def test_run_mode_comes_from_the_yaml(self) -> None:
        self.assertEqual(_resolve(_DOC)["run_mode"], "HISTORICAL")
        self.assertEqual(_resolve({**_DOC, "run_mode": "live"})["run_mode"], "LIVE")
        self.assertEqual(_resolve({**_DOC, "run_mode": "HISTORICAL_AND_REPLAY"})["mode"], "historical")

    def test_dates_become_yyyymmdd(self) -> None:
        config = _resolve({**_DOC, "end": "2024-01-06T00:00:00Z"})
        self.assertEqual(config["start"], "20050101")
        self.assertEqual(config["end"], "20240106")
        again = _resolve({**_DOC, "start": 20240102})
        self.assertEqual(again["start"], "20240102")

    def test_ticks_value_is_checked_and_ignored_in_live(self) -> None:
        self.assertEqual(_resolve({**_DOC, "ticks": "shuffle_ohlc"})["ticks"], "SHUFFLE_OHLC")
        with self.assertRaisesRegex(ValueError, "ticks"):
            _resolve({**_DOC, "ticks": "RANDOM"})
        self.assertIsNone(_resolve({**_DOC, "run_mode": "LIVE", "ticks": "SHUFFLE_OHLC"})["ticks"])

    def test_seed_must_be_an_integer(self) -> None:
        self.assertEqual(_resolve({**_DOC, "ticks_seed": 7})["seed"], 7)
        with self.assertRaisesRegex(ValueError, "ticks_seed"):
            _resolve({**_DOC, "ticks_seed": "x"})

    def test_record_comes_from_the_yaml_flag(self) -> None:
        self.assertTrue(_resolve({**_DOC, "recorder": True})["record"])
        self.assertFalse(_resolve({**_DOC, "record": False, "recorder": True})["record"])
        self.assertTrue(_resolve({**_DOC, "record": "true"})["record"])
        with self.assertRaisesRegex(ValueError, "record"):
            _resolve({**_DOC, "record": "maybe"})

    def test_record_is_refused_for_day_bars(self) -> None:
        with self.assertRaisesRegex(ValueError, "frequency day"):
            _resolve({**_DOC, "frequency": "day", "record": True})
        with self.assertRaisesRegex(ValueError, "frequency day"):
            _resolve({**_DOC, "run_mode": "HISTORICAL_AND_REPLAY", "frequency": "day", "record": True})

    def test_record_is_allowed_for_intraday_dynamic_and_live(self) -> None:
        for frequency in ("1 minute", "5 minute", "15 minutes", "dynamic"):
            config = _resolve({**_DOC, "frequency": frequency, "record": True})
            self.assertTrue(config["record"])
        live = _resolve({**_DOC, "run_mode": "LIVE", "frequency": "day", "record": True})
        self.assertTrue(live["record"])

    def test_day_frequency_without_record_is_fine(self) -> None:
        self.assertFalse(_resolve({**_DOC, "frequency": "day"})["record"])

    def test_relative_log_and_record_dirs_resolve_against_the_module(self) -> None:
        with tempfile.TemporaryDirectory() as raw:
            folder = Path(raw)
            config = _resolve({**_DOC, "logs_dir": "logs/live", "records_dir": "records/live"}, folder)
        self.assertEqual(config["logs_dir"], str((folder / "logs" / "live").resolve()))
        self.assertEqual(config["records_dir"], str((folder / "records" / "live").resolve()))


class TestForSubscriber(unittest.TestCase):
    def setUp(self) -> None:
        self.config = _resolve({**_DOC, "end": "20240106"})

    def test_matching_or_missing_keys_get_the_full_stream(self) -> None:
        self.assertIsNone(for_subscriber(self.config, {}))
        incoming = {"mode": "Historical", "frequency": "1 minute", "start": "2005-01-01", "exchange": "nse"}
        self.assertIsNone(for_subscriber(self.config, incoming))
        self.assertIsNone(for_subscriber(self.config, {"instruments": ["TCS", "RELIANCE"]}))

    def test_a_subset_narrows_only_that_connection(self) -> None:
        self.assertEqual(for_subscriber(self.config, {"instruments": ["TCS"]}), ["TCS"])

    def test_a_different_stream_is_refused(self) -> None:
        for key, value in (("mode", "live"), ("frequency", "day"), ("start", "20240101"), ("end", "20240107"), ("exchange", "BSE")):
            with self.assertRaisesRegex(ValueError, key):
                for_subscriber(self.config, {key: value})

    def test_unknown_instruments_are_refused(self) -> None:
        with self.assertRaisesRegex(ValueError, "INFY"):
            for_subscriber(self.config, {"instruments": ["INFY"]})
        with self.assertRaisesRegex(ValueError, "list"):
            for_subscriber(self.config, {"instruments": "TCS"})

    def test_other_keys_are_ignored(self) -> None:
        self.assertIsNone(for_subscriber(self.config, {"protocol": "ws", "dry_run": True, "data_stream_frequency": 5}))


class TestLoad(unittest.TestCase):
    def test_the_instance_file_is_returned(self) -> None:
        with tempfile.TemporaryDirectory() as raw:
            path = Path(raw) / "live.yaml"
            path.write_text("port: 7002\nrun_mode: LIVE\n", encoding="utf-8")
            self.assertEqual(load(path), {"port": 7002, "run_mode": "LIVE"})

    def test_a_non_mapping_is_refused(self) -> None:
        with tempfile.TemporaryDirectory() as raw:
            path = Path(raw) / "bad.yaml"
            path.write_text("- item\n", encoding="utf-8")
            with self.assertRaisesRegex(ValueError, "mapping"):
                load(path)
