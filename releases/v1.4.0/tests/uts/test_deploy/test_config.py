"""Deploy copies an instance config into start-configs and records the bounce choice."""

from __future__ import annotations

import tempfile
import unittest
from pathlib import Path

from deploy import tpNseEquity_deploy as deploy

_ROOT = Path(__file__).resolve().parents[5]
_DEFAULT = (_ROOT / "start-configs" / "default.yaml").read_text(encoding="utf-8")


class TestInstallStartConfigs(unittest.TestCase):
    def test_without_config_bounce_uses_default(self) -> None:
        with tempfile.TemporaryDirectory() as raw:
            source, base = _trees(Path(raw))
            active = deploy.install_start_configs("mac", "me", str(base), source, None)
            module = base / "tpNseEquity"
            self.assertEqual(active, "default.yaml")
            self.assertEqual((module / "start-configs" / "default.yaml").read_text(encoding="utf-8"), _DEFAULT)
            self.assertEqual((module / "start-configs" / "active").read_text(encoding="utf-8"), "default.yaml\n")

    def test_config_is_copied_and_recorded(self) -> None:
        with tempfile.TemporaryDirectory() as raw:
            source, base = _trees(Path(raw))
            chosen = Path(raw) / "live.yaml"
            chosen.write_text("name: live\nport: 7002\nrun_mode: LIVE\n", encoding="utf-8")
            active = deploy.install_start_configs("mac", "me", str(base), source, chosen)
            module = base / "tpNseEquity"
            self.assertEqual(active, "live.yaml")
            self.assertEqual((module / "start-configs" / "live.yaml").read_text(encoding="utf-8"), chosen.read_text(encoding="utf-8"))
            self.assertEqual((module / "start-configs" / "active").read_text(encoding="utf-8"), "live.yaml\n")
            self.assertTrue((module / "start-configs" / "default.yaml").is_file())

    def test_a_later_deploy_keeps_an_earlier_copied_config(self) -> None:
        with tempfile.TemporaryDirectory() as raw:
            source, base = _trees(Path(raw))
            kept = base / "tpNseEquity" / "start-configs" / "old.yaml"
            kept.parent.mkdir(parents=True)
            kept.write_text("name: old\n", encoding="utf-8")
            deploy.sync_files("mac", "me", str(base), source)
            deploy.install_start_configs("mac", "me", str(base), source, None)
            self.assertEqual(kept.read_text(encoding="utf-8"), "name: old\n")

    def test_missing_config_is_refused(self) -> None:
        with tempfile.TemporaryDirectory() as raw:
            source, base = _trees(Path(raw))
            with self.assertRaises(deploy._Failed):
                deploy.install_start_configs("mac", "me", str(base), source, Path(raw) / "missing.yaml")


class TestMainArgs(unittest.TestCase):
    def test_config_flag_is_accepted_by_the_parser(self) -> None:
        parsed = deploy._parse(["deploy", "mac", "me", "/tmp/tp", "--config", "/tmp/live.yaml"])
        self.assertIsNotNone(parsed)
        assert parsed is not None
        self.assertEqual(parsed.config, "/tmp/live.yaml")

    def test_wrong_arguments_exit_with_usage(self) -> None:
        self.assertEqual(deploy.main(["deploy"]), 2)


def _trees(root: Path) -> tuple[Path, Path]:
    source = root / "src"
    (source / "start-configs").mkdir(parents=True)
    (source / "start-configs" / "default.yaml").write_text(_DEFAULT, encoding="utf-8")
    (source / "deploy" / "scripts").mkdir(parents=True)
    (source / "main.py").write_text("", encoding="utf-8")
    base = root / "host"
    (base / "tpNseEquity").mkdir(parents=True)
    return source, base
