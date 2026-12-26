"""Recording and replay use records_dir from the instance config."""

from __future__ import annotations

import tempfile
import unittest
from datetime import date, datetime, timedelta, timezone
from pathlib import Path

from services.recorder import BARS, Archive, Recorder

_IST = timezone(timedelta(hours=5, minutes=30))
_CONFIG = {
    "exchange": "NSE",
    "frequency": "1 minute",
    "instruments": ["RELIANCE"],
}


class TestRecordsDir(unittest.TestCase):
    def test_recorder_and_archive_use_the_config_directory(self) -> None:
        with tempfile.TemporaryDirectory() as raw:
            folder = Path(raw)
            records = folder / "custom-records"
            config = {**_CONFIG, "records_dir": str(records)}
            recorder = Recorder(folder, config, BARS, now=lambda: datetime(2024, 1, 2, 16, 0, tzinfo=_IST))
            recorder.register()
            recorder.add(
                [
                    {
                        "instrument": "RELIANCE",
                        "exchange": "NSE",
                        "time": "2024-01-02T10:00:00+05:30",
                        "open": "1.00",
                        "high": "1.00",
                        "low": "1.00",
                        "close": "1.00",
                        "volume": "1",
                    }
                ]
            )
            recorder.close()
            self.assertTrue((records / "hashes.json").is_file())
            self.assertFalse((folder / "records").exists())
            archive = Archive(folder, config)
            self.assertIsNotNone(archive.find(date(2024, 1, 2)))
