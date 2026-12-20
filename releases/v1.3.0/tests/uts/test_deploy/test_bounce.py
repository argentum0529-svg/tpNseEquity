"""Bounce chooses the recorded config, or default.yaml when none was recorded."""

from __future__ import annotations

import os
import subprocess
import tempfile
import unittest
from pathlib import Path

_ROOT = Path(__file__).resolve().parents[5]


class TestBounceConfig(unittest.TestCase):
    def test_execute_requires_a_config_argument(self) -> None:
        result = subprocess.run(
            [str(_ROOT / "execute")],
            capture_output=True,
            text=True,
            check=False,
        )
        self.assertEqual(result.returncode, 2)
        self.assertIn("usage:", result.stderr)

    def test_without_active_common_sh_selects_default(self) -> None:
        with tempfile.TemporaryDirectory() as raw:
            module = _module(Path(raw), active=None)
            chosen = _config_of(module)
        self.assertTrue(chosen.endswith("start-configs/default.yaml"))

    def test_active_selects_the_recorded_config(self) -> None:
        with tempfile.TemporaryDirectory() as raw:
            module = _module(Path(raw), active="live.yaml")
            (module / "start-configs" / "live.yaml").write_text("port: 7002\nlogs_dir: logs/live\n", encoding="utf-8")
            chosen = _config_of(module)
            log_dir = _log_dir_of(module)
        self.assertTrue(chosen.endswith("start-configs/live.yaml"))
        self.assertTrue(log_dir.endswith("logs/live"))


def _module(root: Path, active: str | None) -> Path:
    module = root / "tpNseEquity"
    scripts = module / "deploy" / "scripts"
    scripts.mkdir(parents=True)
    (module / "start-configs").mkdir()
    (module / "start-configs" / "default.yaml").write_text(
        (_ROOT / "start-configs" / "default.yaml").read_text(encoding="utf-8"),
        encoding="utf-8",
    )
    (scripts / "common.sh").write_text((_ROOT / "deploy" / "scripts" / "common.sh").read_text(encoding="utf-8"), encoding="utf-8")
    if active is not None:
        (module / "start-configs" / "active").write_text(active + "\n", encoding="utf-8")
    return module


def _config_of(module: Path) -> str:
    script = f'. "{module}/deploy/scripts/common.sh"\nprintf "%s\\n" "$CONFIG"\n'
    result = subprocess.run(["bash", "-s"], input=script, capture_output=True, text=True, check=False, env=os.environ)
    if result.returncode != 0:
        raise AssertionError(result.stderr)
    return result.stdout.strip()


def _log_dir_of(module: Path) -> str:
    script = f'. "{module}/deploy/scripts/common.sh"\nprintf "%s\\n" "$LOG_DIR"\n'
    result = subprocess.run(["bash", "-s"], input=script, capture_output=True, text=True, check=False, env=os.environ)
    if result.returncode != 0:
        raise AssertionError(result.stderr)
    return result.stdout.strip()
