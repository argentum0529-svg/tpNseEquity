"""Install tpNseEquity on one host: files, a shared .venv, and its dependencies.

Usage: tpNseEquity_deploy.py <hostname> <user> <basepath>

The module is copied to <basepath>/tpNseEquity. The virtual environment is <basepath>/.venv, next to
the module directory. It is created when missing, and requirements.txt is installed into it when the
venv is new, when requirements.txt changed since the last install, or when a listed package is
missing. The process itself is started by the cron jobs in scheduler_config.json, not here.
"""

from __future__ import annotations

import getpass
import hashlib
import re
import shlex
import socket
import subprocess
import sys
from pathlib import Path

_NAME = "tpNseEquity"
_MAC = frozenset({"mac", "mac.lan"})
_GREEN = "\033[32m"
_YELLOW = "\033[33m"
_RED = "\033[31m"
_RESET = "\033[0m"
_EXCLUDES = (
    ".git",
    ".venv",
    ".env",
    "__pycache__",
    "*.pyc",
    ".pytest_cache",
    ".mypy_cache",
    "deploy/.cache",
    "records",
    "logs",
    "run",
)


class _Failed(Exception):
    pass


def _write(color: str, message: str) -> None:
    sys.stderr.write(f"{color}[{_NAME} deploy script] {message}{_RESET}\n")


def info(message: str) -> None:
    _write(_GREEN, message)


def warn(message: str) -> None:
    _write(_YELLOW, message)


def error(message: str) -> None:
    _write(_RED, message)


def _is_remote(host: str, user: str) -> bool:
    if host.casefold() in _MAC:
        return False
    return not (host == socket.gethostname() and user == getpass.getuser())


def _expand(basepath: str, remote: bool) -> str:
    """A path string for the target. Local paths are made absolute; remote ones keep a leading ~."""
    if remote:
        return basepath.rstrip("/") or "/"
    return str(Path(basepath).expanduser().resolve())


def _shell(script: str, host: str, user: str) -> subprocess.CompletedProcess[str]:
    if _is_remote(host, user):
        command = ["ssh", "-o", "BatchMode=yes", "-o", "ConnectTimeout=5", f"{user}@{host}", "bash -s"]
    else:
        command = ["bash", "-s"]
    return subprocess.run(command, input=script, capture_output=True, text=True, check=False)


def _checked(result: subprocess.CompletedProcess[str], fallback: str) -> str:
    if result.returncode != 0:
        detail = (result.stderr or result.stdout).strip().splitlines()
        raise _Failed(detail[-1] if detail else fallback)
    return result.stdout


def requirement_names(text: str) -> list[str]:
    names: list[str] = []
    for line in text.splitlines():
        entry = line.split("#", 1)[0].strip()
        if not entry or entry.startswith("-"):
            continue
        name = re.split(r"[<>=!~;\[ ]", entry, maxsplit=1)[0]
        if name:
            names.append(name)
    return names


def requirements_digest(text: str) -> str:
    return hashlib.sha256(text.encode("utf-8")).hexdigest()


def venv_script(base: str, names: list[str], digest: str) -> str:
    """Bash that creates <base>/.venv if missing and installs requirements only when needed."""
    quoted = " ".join(shlex.quote(name) for name in names)
    return f"""set -euo pipefail
BASE={_path(base)}
VENV="$BASE/.venv"
MODULE="$BASE/{_NAME}"
STAMP="$VENV/.requirements.sha256"
WANT={shlex.quote(digest)}
NEW=0
if [ ! -x "$VENV/bin/python" ]; then
  python3 -m venv "$VENV"
  NEW=1
fi
NEED="$NEW"
if [ "$(cat "$STAMP" 2>/dev/null || true)" != "$WANT" ]; then
  NEED=1
fi
for name in {quoted}; do
  if ! "$VENV/bin/python" -m pip show -q "$name" >/dev/null 2>&1; then
    NEED=1
  fi
done
if [ "$NEED" = 1 ]; then
  "$VENV/bin/python" -m pip install --disable-pip-version-check -r "$MODULE/requirements.txt"
  echo "$WANT" > "$STAMP"
  echo installed
else
  echo unchanged
fi
"""


def _path(path: str) -> str:
    """Quote a path for bash while keeping a leading ~ expandable."""
    if path == "~":
        return '"$HOME"'
    if path.startswith("~/"):
        return '"$HOME"/' + shlex.quote(path[2:])
    return shlex.quote(path)


def ensure_directories(host: str, user: str, base: str) -> None:
    script = f"set -e\nmkdir -p {_path(base)}/{_NAME}\n"
    _checked(_shell(script, host, user), f"cannot create {base}/{_NAME}")


def sync_files(host: str, user: str, base: str, source: Path) -> None:
    remote = _is_remote(host, user)
    dest = f"{base}/{_NAME}"
    if not remote and Path(dest).resolve() == source.resolve():
        info("files already at destination")
        return
    command = ["rsync", "-a", "--delete"]
    for pattern in _EXCLUDES:
        command += ["--exclude", pattern]
    command.append(f"{source}/")
    command.append(f"{user}@{host}:{dest}/" if remote else f"{dest}/")
    _checked(subprocess.run(command, capture_output=True, text=True, check=False), "rsync failed")


def finish_files(host: str, user: str, base: str) -> None:
    """Make scripts runnable, create working directories, and seed .env once from .env.example."""
    module = f"{_path(base)}/{_NAME}"
    script = f"""set -e
MODULE={module}
chmod u+x "$MODULE"/deploy/scripts/*.sh
mkdir -p "$MODULE/logs" "$MODULE/records" "$MODULE/run"
if [ ! -f "$MODULE/.env" ] && [ -f "$MODULE/.env.example" ]; then
  cp "$MODULE/.env.example" "$MODULE/.env"
  chmod 600 "$MODULE/.env"
  echo seeded
fi
"""
    if _checked(_shell(script, host, user), "cannot finish the install").strip() == "seeded":
        warn(f"{base}/{_NAME}/.env was created from .env.example; fill in the broker keys")


def ensure_venv(host: str, user: str, base: str, source: Path) -> None:
    requirements = source / "requirements.txt"
    if not requirements.is_file():
        raise _Failed(f"missing requirements.txt in {source.name}")
    text = requirements.read_text(encoding="utf-8")
    script = venv_script(base, requirement_names(text), requirements_digest(text))
    outcome = _checked(_shell(script, host, user), "venv setup failed").strip().splitlines()
    info("dependencies installed" if outcome and outcome[-1] == "installed" else "dependencies already in place")


def main(argv: list[str]) -> int:
    if len(argv) != 4:
        error("usage: tpNseEquity_deploy.py <hostname> <user> <basepath>")
        return 2
    host, user, basepath = argv[1], argv[2], argv[3]
    source = Path(__file__).resolve().parents[1]
    base = _expand(basepath, _is_remote(host, user))
    try:
        if _is_remote(host, user):
            _checked(_shell("true", host, user), f"cannot reach {user}@{host}")
        ensure_directories(host, user, base)
        sync_files(host, user, base, source)
        finish_files(host, user, base)
        ensure_venv(host, user, base, source)
    except _Failed as failure:
        error(str(failure))
        return 1
    info(f"deployed to {user}@{host}:{base}/{_NAME}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main(sys.argv))
