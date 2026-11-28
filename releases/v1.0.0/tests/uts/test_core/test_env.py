import tempfile
import unittest
from pathlib import Path

from core.env import Env
from core.logging import setup_logging


class TestEnv(unittest.TestCase):
    def test_env_reads_the_token_file(self) -> None:
        with tempfile.TemporaryDirectory() as raw:
            folder = Path(raw)
            (folder / ".env").write_text("BROKER_NAME=zerodha\nBROKER_API_KEY=key\nBROKER_API_SECRET=secret\n", encoding="utf-8")
            token = folder / "access_token"
            token.write_text("session-token\n", encoding="utf-8")
            env = Env.load(folder, token, environ={})
            env.require()
        self.assertEqual(env.access_token, "session-token")
        self.assertEqual(env.api_key, "key")

    def test_real_environment_wins_over_dotenv(self) -> None:
        with tempfile.TemporaryDirectory() as raw:
            folder = Path(raw)
            (folder / ".env").write_text("BROKER_NAME=zerodha\nRUN_MODE=LIVE\nRECORD=0\n", encoding="utf-8")
            env = Env.load(folder, folder / "missing", environ={"RUN_MODE": "HISTORICAL", "OTHER": "x"})
        self.assertEqual(env.values["RUN_MODE"], "HISTORICAL")
        self.assertEqual(env.values["RECORD"], "0")
        self.assertNotIn("OTHER", env.values)

    def test_missing_token_stops_startup(self) -> None:
        with tempfile.TemporaryDirectory() as raw:
            folder = Path(raw)
            (folder / ".env").write_text("BROKER_NAME=zerodha\nBROKER_API_KEY=key\n", encoding="utf-8")
            env = Env.load(folder, folder / "missing", environ={})
            with self.assertRaisesRegex(SystemExit, "access token"):
                env.require()


class TestSetupLogging(unittest.TestCase):
    def test_log_file_has_no_color_codes(self) -> None:
        with tempfile.TemporaryDirectory() as raw:
            log = setup_logging(Path(raw))
            log.info("listening on 127.0.0.1:7001")
            for handler in log.handlers:
                handler.flush()
            text = (Path(raw) / "logs" / "tpNseEquity.log").read_text(encoding="utf-8")
            for handler in list(log.handlers):
                log.removeHandler(handler)
                handler.close()
        self.assertIn("[tpNseEquity]", text)
        self.assertIn("listening on 127.0.0.1:7001", text)
        self.assertNotIn("\033", text)
