"""One instance YAML is the whole plant config."""

from __future__ import annotations

import tempfile
import unittest
from pathlib import Path

from core.config import load, resolve

_ROOT = Path(__file__).resolve().parents[5]


class TestDefaultConfig(unittest.TestCase):
    def test_shipped_default_resolves(self) -> None:
        document = load(_ROOT / "start-configs" / "default.yaml")
        config = resolve(document, _ROOT)
        self.assertEqual(config["run_mode"], "LIVE")
        self.assertEqual(config["port"], 7001)
        self.assertTrue(config["record"])
        self.assertEqual(config["logs_dir"], str((_ROOT / "logs").resolve()))
        self.assertEqual(config["records_dir"], str((_ROOT / "records").resolve()))


class TestInstancePaths(unittest.TestCase):
    def test_absolute_dirs_are_kept(self) -> None:
        with tempfile.TemporaryDirectory() as raw:
            folder = Path(raw)
            logs = folder / "out-logs"
            records = folder / "out-records"
            config = resolve(
                {
                    "run_mode": "HISTORICAL",
                    "frequency": "1 minute",
                    "instruments": ["RELIANCE"],
                    "start": "20240101",
                    "logs_dir": str(logs),
                    "records_dir": str(records),
                },
                folder / "module",
            )
        self.assertEqual(config["logs_dir"], str(logs.resolve()))
        self.assertEqual(config["records_dir"], str(records.resolve()))
