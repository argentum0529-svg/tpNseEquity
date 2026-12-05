"""Prompts and .env writing for the v1.1.0 deploy."""

from __future__ import annotations

import io
import os
import stat
import subprocess
import sys
import tempfile
import unittest
from collections.abc import Callable
from pathlib import Path

import yaml

from deploy import tpNseEquity_deploy as deploy

_ROOT = Path(__file__).resolve().parents[5]
_GIT_ENV = os.environ | {
    "GIT_AUTHOR_NAME": "test",
    "GIT_AUTHOR_EMAIL": "test@example.com",
    "GIT_COMMITTER_NAME": "test",
    "GIT_COMMITTER_EMAIL": "test@example.com",
}


class TestAsk(unittest.TestCase):
    def test_enter_keeps_the_current_value(self) -> None:
        self.assertEqual(_answer("\n", lambda: deploy._ask("BROKER_API_KEY", "kept")), "kept")

    def test_typed_value_replaces_the_current_one(self) -> None:
        self.assertEqual(_answer("typed\n", lambda: deploy._ask("BROKER_API_KEY", "kept")), "typed")

    def test_a_blank_required_answer_is_refused(self) -> None:
        self.assertEqual(_answer("\n\nabc\n", lambda: deploy._ask("BROKER_API_KEY", None)), "abc")


class TestWriteEnv(unittest.TestCase):
    def test_replaces_the_file_and_sets_mode_600(self) -> None:
        with tempfile.TemporaryDirectory() as raw:
            base = Path(raw)
            deploy.write_env(
                "mac",
                "me",
                str(base),
                {"BROKER_NAME": "zerodha", "BROKER_API_KEY": "key", "BROKER_API_SECRET": "secret"},
            )
            path = base / "tpNseEquity" / ".env"
            self.assertEqual(
                path.read_text(encoding="utf-8"),
                "BROKER_NAME=zerodha\nBROKER_API_KEY=key\nBROKER_API_SECRET=secret\n",
            )
            self.assertEqual(stat.S_IMODE(path.stat().st_mode), 0o600)


class TestSchema(unittest.TestCase):
    def test_release_config_sets_the_token_flag_and_the_env_keys(self) -> None:
        loaded = yaml.safe_load((_ROOT / "releases" / "v1.1.0" / "config.yaml").read_text(encoding="utf-8"))
        self.assertIs(loaded["need_access_token"], True)
        with tempfile.TemporaryDirectory() as raw:
            root = Path(raw)
            release = root / "releases" / "v1.1.0"
            release.mkdir(parents=True)
            (release / "config.yaml").write_text(
                (_ROOT / "releases" / "v1.1.0" / "config.yaml").read_text(encoding="utf-8"),
                encoding="utf-8",
            )
            subprocess.run(["git", "init"], cwd=root, check=True, capture_output=True)
            subprocess.run(["git", "add", "releases/v1.1.0/config.yaml"], cwd=root, check=True, capture_output=True)
            subprocess.run(["git", "commit", "-m", "release"], cwd=root, check=True, capture_output=True, env=_GIT_ENV)
            subprocess.run(["git", "tag", "v1.1.0"], cwd=root, check=True, capture_output=True)
            fixed, optional, required = deploy._schema(root)
        self.assertEqual(fixed, ["BROKER_NAME"])
        self.assertEqual(optional, [])
        self.assertEqual(required, ["BROKER_API_KEY", "BROKER_API_SECRET"])


class TestEnsureEnv(unittest.TestCase):
    def test_fixed_name_is_not_prompted_and_empty_keys_are_asked(self) -> None:
        with tempfile.TemporaryDirectory() as raw:
            root, base = _tagged_source(Path(raw))
            module = base / "tpNseEquity"
            module.mkdir(parents=True)
            (module / ".env").write_text("BROKER_NAME=zerodha\nBROKER_API_KEY=\nBROKER_API_SECRET=\n", encoding="utf-8")
            values = _answer(
                "key-1\nsecret-1\n",
                lambda: deploy.ensure_env("mac", "me", str(base), root),
            )
        self.assertEqual(
            values,
            {"BROKER_NAME": "zerodha", "BROKER_API_KEY": "key-1", "BROKER_API_SECRET": "secret-1"},
        )

    def test_enter_keeps_a_key_already_on_the_host(self) -> None:
        with tempfile.TemporaryDirectory() as raw:
            root, base = _tagged_source(Path(raw))
            module = base / "tpNseEquity"
            module.mkdir(parents=True)
            (module / ".env").write_text("BROKER_API_KEY=already\n", encoding="utf-8")
            values = _answer(
                "\nsecret-1\n",
                lambda: deploy.ensure_env("mac", "me", str(base), root),
            )
        self.assertEqual(values["BROKER_NAME"], "zerodha")
        self.assertEqual(values["BROKER_API_KEY"], "already")
        self.assertEqual(values["BROKER_API_SECRET"], "secret-1")


def _answer[T](text: str, call: Callable[[], T]) -> T:
    previous_in = sys.stdin
    previous_out = sys.stdout
    sys.stdin = io.StringIO(text)
    sys.stdout = io.StringIO()
    try:
        return call()
    finally:
        sys.stdin = previous_in
        sys.stdout = previous_out


def _tagged_source(folder: Path) -> tuple[Path, Path]:
    root = folder / "src"
    release = root / "releases" / "v1.1.0"
    release.mkdir(parents=True)
    (release / "config.yaml").write_text(
        (_ROOT / "releases" / "v1.1.0" / "config.yaml").read_text(encoding="utf-8"),
        encoding="utf-8",
    )
    (root / ".env.example").write_text(
        "BROKER_NAME=zerodha\nBROKER_API_KEY=\nBROKER_API_SECRET=\n",
        encoding="utf-8",
    )
    subprocess.run(["git", "init"], cwd=root, check=True, capture_output=True)
    subprocess.run(["git", "add", "releases/v1.1.0/config.yaml", ".env.example"], cwd=root, check=True, capture_output=True)
    subprocess.run(["git", "commit", "-m", "release"], cwd=root, check=True, capture_output=True, env=_GIT_ENV)
    subprocess.run(["git", "tag", "v1.1.0"], cwd=root, check=True, capture_output=True)
    return root, folder / "host"
