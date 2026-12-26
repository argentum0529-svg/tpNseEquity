"""Agent notes shipped with the module."""

from __future__ import annotations

import unittest
from pathlib import Path

_ROOT = Path(__file__).resolve().parents[5]
_AGENT_FILES = (
    "start.md",
    "recording.md",
    "dag.md",
    "secrets.md",
    "files.md",
)


class TestAgentDocs(unittest.TestCase):
    def test_agents_md_points_at_the_agents_folder(self) -> None:
        text = (_ROOT / "AGENTS.md").read_text(encoding="utf-8")
        self.assertIn("agents/", text)
        for name in _AGENT_FILES:
            self.assertIn(f"agents/{name}", text)

    def test_agent_files_exist_and_keep_secrets_out(self) -> None:
        secrets = (_ROOT / "agents" / "secrets.md").read_text(encoding="utf-8")
        self.assertIn(".env", secrets)
        self.assertIn(".access_token", secrets)
        for name in _AGENT_FILES:
            path = _ROOT / "agents" / name
            self.assertTrue(path.is_file(), name)
            body = path.read_text(encoding="utf-8")
            self.assertNotIn("BROKER_API_KEY=", body)
            self.assertNotIn("BROKER_API_SECRET=", body)
