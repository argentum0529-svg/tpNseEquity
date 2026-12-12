"""The standard config file that the simulator reads."""

from __future__ import annotations

import json
import re
import tempfile
import unittest
from datetime import date
from pathlib import Path

from services.recorder import (
    BAR_COLUMNS,
    TICK_COLUMNS,
    Recorder,
    config_document,
    config_file_name,
    file_name,
)
from tools.export_config import export

_CONFIG = {"exchange": "NSE", "frequency": "1 minute", "instruments": ["TCS", "RELIANCE"]}


class ConfigFile(unittest.TestCase):
    def setUp(self) -> None:
        holder = tempfile.TemporaryDirectory()
        self.addCleanup(holder.cleanup)
        self.folder = Path(holder.name)
        self.records = self.folder / "records"

    def test_register_writes_the_config_file(self) -> None:
        recorder = Recorder(self.folder, _CONFIG, "bars")
        recorder.register()
        path = self.records / config_file_name(recorder.hash)
        self.assertTrue(path.is_file())
        found = json.loads(path.read_text(encoding="utf-8"))
        self.assertEqual(found, config_document(recorder.config, recorder.hash, "bars"))
        self.assertEqual(found["schema_version"], 1)
        self.assertEqual([c["name"] for c in found["columns"]], list(BAR_COLUMNS))
        self.assertEqual(found["instruments"], ["RELIANCE", "TCS"])

    def test_tick_recording_uses_tick_columns(self) -> None:
        recorder = Recorder(self.folder, _CONFIG, "ticks")
        recorder.register()
        found = json.loads((self.records / config_file_name(recorder.hash)).read_text(encoding="utf-8"))
        self.assertEqual(found["frequency"], "ticks")
        self.assertEqual([c["name"] for c in found["columns"]], list(TICK_COLUMNS))

    def test_second_register_leaves_the_file_alone(self) -> None:
        recorder = Recorder(self.folder, _CONFIG, "bars")
        recorder.register()
        path = self.records / config_file_name(recorder.hash)
        before = path.stat().st_mtime_ns
        Recorder(self.folder, _CONFIG, "bars").register()
        self.assertEqual(path.stat().st_mtime_ns, before)
        self.assertFalse((self.records / (path.name + ".tmp")).exists())

    def test_old_recording_without_the_file_gets_it(self) -> None:
        recorder = Recorder(self.folder, _CONFIG, "bars")
        recorder.register()
        path = self.records / config_file_name(recorder.hash)
        path.unlink()
        Recorder(self.folder, _CONFIG, "bars").register()
        self.assertTrue(path.is_file())

    def test_regex_matches_only_finished_day_files(self) -> None:
        recorder = Recorder(self.folder, _CONFIG, "bars")
        pattern = re.compile(config_document(recorder.config, recorder.hash, "bars")["file_regex"])
        good = file_name(recorder.hash, date(2024, 1, 2))
        match = pattern.fullmatch(good)
        self.assertIsNotNone(match)
        assert match is not None
        self.assertEqual(match.group("date"), "20240102")
        for other in (good + ".part", good + ".tmp", "tpNseEquity_zzzzzzzz_20240102.pq", "other.pq"):
            self.assertIsNone(pattern.fullmatch(other))

    def test_export_back_fills_from_hashes_json(self) -> None:
        bars = Recorder(self.folder, _CONFIG, "bars")
        ticks = Recorder(self.folder, _CONFIG, "ticks")
        bars.register()
        ticks.register()
        for recorder in (bars, ticks):
            (self.records / config_file_name(recorder.hash)).unlink()
        written = export(self.records)
        self.assertEqual(len(written), 2)
        for recorder in (bars, ticks):
            path = self.records / config_file_name(recorder.hash)
            self.assertEqual(
                json.loads(path.read_text(encoding="utf-8")),
                config_document(recorder.config, recorder.hash, recorder.kind),
            )


if __name__ == "__main__":
    unittest.main()
