import subprocess
import tempfile
import unittest
from pathlib import Path

from deploy import tpNseEquity_deploy as deploy

_ROOT = Path(__file__).resolve().parents[5]


class TestRequirementNames(unittest.TestCase):
    def test_strips_versions_comments_and_options(self) -> None:
        text = "# libs\nhttpx>=0.27\npyarrow[x]==15  # fast\n\n-r other.txt\nwebsockets\n"
        self.assertEqual(deploy.requirement_names(text), ["httpx", "pyarrow", "websockets"])

    def test_the_shipped_requirements_name_every_dependency(self) -> None:
        names = deploy.requirement_names((_ROOT / "requirements.txt").read_text(encoding="utf-8"))
        for needed in ("httpx", "kiteconnect", "pyarrow", "pyyaml", "websockets"):
            self.assertIn(needed, names)


class TestRequirementsDigest(unittest.TestCase):
    def test_changes_with_the_text(self) -> None:
        self.assertEqual(deploy.requirements_digest("a\n"), deploy.requirements_digest("a\n"))
        self.assertNotEqual(deploy.requirements_digest("a\n"), deploy.requirements_digest("b\n"))


class TestVenvScript(unittest.TestCase):
    def test_creates_the_venv_once_and_only_reinstalls_when_requirements_change(self) -> None:
        with tempfile.TemporaryDirectory() as raw:
            base = Path(raw).resolve()
            module = base / "tpNseEquity"
            module.mkdir()
            (module / "requirements.txt").write_text("", encoding="utf-8")

            def run(digest: str) -> str:
                script = deploy.venv_script(str(base), [], digest)
                result = subprocess.run(["bash", "-s"], input=script, capture_output=True, text=True, check=False)
                self.assertEqual(result.returncode, 0, result.stderr)
                return result.stdout.strip().splitlines()[-1]

            self.assertEqual(run("one"), "installed")
            self.assertTrue((base / ".venv" / "bin" / "python").is_file())
            self.assertEqual(run("one"), "unchanged")
            self.assertEqual(run("two"), "installed")

    def test_the_venv_sits_beside_the_module_directory(self) -> None:
        script = deploy.venv_script("/srv/tp", ["httpx"], "d")
        self.assertIn('VENV="$BASE/.venv"', script)
        self.assertIn('MODULE="$BASE/tpNseEquity"', script)
        self.assertIn("for name in httpx; do", script)


class TestSyncFiles(unittest.TestCase):
    def test_copies_the_module_without_secrets_or_data_and_seeds_env_once(self) -> None:
        with tempfile.TemporaryDirectory() as raw:
            source = Path(raw) / "src"
            (source / "deploy" / "scripts").mkdir(parents=True)
            (source / "records").mkdir()
            (source / "deploy" / "scripts" / "bounce.sh").write_text("#!/bin/sh\n", encoding="utf-8")
            (source / "records" / "x.pq").write_text("data", encoding="utf-8")
            (source / ".env").write_text("SECRET=1\n", encoding="utf-8")
            (source / ".env.example").write_text("BROKER_NAME=zerodha\n", encoding="utf-8")
            (source / "main.py").write_text("", encoding="utf-8")
            (source / "execute").write_text("#!/bin/sh\n", encoding="utf-8")
            base = Path(raw) / "host"
            deploy.ensure_directories("mac", "me", str(base))
            deploy.sync_files("mac", "me", str(base), source)
            deploy.finish_files("mac", "me", str(base))
            module = base / "tpNseEquity"
            self.assertTrue((module / "main.py").is_file())
            self.assertFalse((module / "records" / "x.pq").exists())
            self.assertEqual((module / ".env").read_text(encoding="utf-8"), "BROKER_NAME=zerodha\n")
            self.assertTrue((module / "deploy" / "scripts" / "bounce.sh").stat().st_mode & 0o100)
            for folder in ("logs", "records", "run"):
                self.assertTrue((module / folder).is_dir())
            (module / ".env").write_text("FILLED=1\n", encoding="utf-8")
            deploy.sync_files("mac", "me", str(base), source)
            deploy.finish_files("mac", "me", str(base))
            self.assertEqual((module / ".env").read_text(encoding="utf-8"), "FILLED=1\n")


class TestMain(unittest.TestCase):
    def test_wrong_arguments_exit_with_usage(self) -> None:
        self.assertEqual(deploy.main(["deploy"]), 2)
