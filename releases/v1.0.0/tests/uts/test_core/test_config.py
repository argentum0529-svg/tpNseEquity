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
}


class TestResolve(unittest.TestCase):
    def test_run_mode_is_required_and_checked(self) -> None:
        with self.assertRaisesRegex(ValueError, "RUN_MODE"):
            resolve(_DOC, {})
        with self.assertRaisesRegex(ValueError, "RUN_MODE"):
            resolve(_DOC, {"RUN_MODE": "FAST"})

    def test_environment_wins_over_the_deprecated_yaml_mode(self) -> None:
        document = {**_DOC, "mode": "historical"}
        self.assertEqual(resolve(document, {})["run_mode"], "HISTORICAL")
        self.assertEqual(resolve(document, {"RUN_MODE": "live"})["run_mode"], "LIVE")
        self.assertEqual(resolve(document, {"RUN_MODE": "HISTORICAL_AND_REPLAY"})["mode"], "historical")

    def test_dates_become_yyyymmdd(self) -> None:
        config = resolve({**_DOC, "end": "2024-01-06T00:00:00Z"}, {"RUN_MODE": "HISTORICAL"})
        self.assertEqual(config["start"], "20050101")
        self.assertEqual(config["end"], "20240106")
        again = resolve({**_DOC, "start": 20240102}, {"RUN_MODE": "HISTORICAL"})
        self.assertEqual(again["start"], "20240102")

    def test_ticks_value_is_checked_and_ignored_in_live(self) -> None:
        self.assertEqual(resolve(_DOC, {"RUN_MODE": "HISTORICAL", "TICKS": "shuffle_ohlc"})["ticks"], "SHUFFLE_OHLC")
        with self.assertRaisesRegex(ValueError, "TICKS"):
            resolve(_DOC, {"RUN_MODE": "HISTORICAL", "TICKS": "RANDOM"})
        self.assertIsNone(resolve(_DOC, {"RUN_MODE": "LIVE", "TICKS": "SHUFFLE_OHLC"})["ticks"])

    def test_seed_must_be_an_integer(self) -> None:
        self.assertEqual(resolve(_DOC, {"RUN_MODE": "HISTORICAL", "TICKS_SEED": "7"})["seed"], 7)
        with self.assertRaisesRegex(ValueError, "TICKS_SEED"):
            resolve(_DOC, {"RUN_MODE": "HISTORICAL", "TICKS_SEED": "x"})

    def test_record_overrides_the_yaml_flag(self) -> None:
        document = {**_DOC, "recorder": True}
        self.assertTrue(resolve(document, {"RUN_MODE": "HISTORICAL"})["record"])
        self.assertFalse(resolve(document, {"RUN_MODE": "HISTORICAL", "RECORD": "0"})["record"])
        self.assertTrue(resolve(_DOC, {"RUN_MODE": "HISTORICAL", "RECORD": "true"})["record"])
        with self.assertRaisesRegex(ValueError, "RECORD"):
            resolve(_DOC, {"RUN_MODE": "HISTORICAL", "RECORD": "maybe"})

    def test_record_is_refused_for_day_bars(self) -> None:
        with self.assertRaisesRegex(ValueError, "frequency day"):
            resolve({**_DOC, "frequency": "day"}, {"RUN_MODE": "HISTORICAL", "RECORD": "1"})
        with self.assertRaisesRegex(ValueError, "frequency day"):
            resolve({**_DOC, "frequency": "day"}, {"RUN_MODE": "HISTORICAL_AND_REPLAY", "RECORD": "1"})

    def test_record_is_allowed_for_intraday_dynamic_and_live(self) -> None:
        for frequency in ("1 minute", "5 minute", "15 minutes", "dynamic"):
            config = resolve({**_DOC, "frequency": frequency}, {"RUN_MODE": "HISTORICAL", "RECORD": "1"})
            self.assertTrue(config["record"])
        live = resolve({**_DOC, "frequency": "day"}, {"RUN_MODE": "LIVE", "RECORD": "1"})
        self.assertTrue(live["record"])

    def test_day_frequency_without_record_is_fine(self) -> None:
        self.assertFalse(resolve({**_DOC, "frequency": "day"}, {"RUN_MODE": "HISTORICAL"})["record"])


class TestForSubscriber(unittest.TestCase):
    def setUp(self) -> None:
        self.config = resolve({**_DOC, "end": "20240106"}, {"RUN_MODE": "HISTORICAL"})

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
    def test_page_replaces_host_and_port(self) -> None:
        with tempfile.TemporaryDirectory() as raw:
            folder = Path(raw)
            (folder / "default.yaml").write_text(
                "host: 127.0.0.1\nip: 127.0.0.1\nport: 7001\nfrequency: day\ninstruments: [RELIANCE]\nstart: '20050101'\n",
                encoding="utf-8",
            )
            page = folder / "page.yaml"
            page.write_text("tape:\n  host: 10.0.0.5\n  port: 7002\n", encoding="utf-8")
            config = load(folder, page)
        self.assertEqual(config["host"], "10.0.0.5")
        self.assertEqual(config["ip"], "10.0.0.5")
        self.assertEqual(config["port"], 7002)

    def test_without_a_page_the_default_is_returned(self) -> None:
        with tempfile.TemporaryDirectory() as raw:
            (Path(raw) / "default.yaml").write_text("port: 7001\n", encoding="utf-8")
            self.assertEqual(load(Path(raw)), {"port": 7001})
