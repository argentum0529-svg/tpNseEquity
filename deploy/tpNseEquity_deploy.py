"""Install tpNseEquity on one host: files, a shared .venv, and its dependencies.

Usage: tpNseEquity_deploy.py <hostname> <user> <basepath> [--config <file>]

The module is copied to <basepath>/tpNseEquity. The virtual environment is <basepath>/.venv, next to
the module directory. It is created when missing, and requirements.txt is installed into it when the
venv is new, when requirements.txt changed since the last install, or when a listed package is
missing. BROKER_API_KEY and BROKER_API_SECRET are prompted and written to .env. start-configs/default.yaml
is always installed. --config copies that instance file into start-configs/ and bounce starts it;
without --config bounce starts default.yaml. The process itself is started by the cron jobs in
scheduler_config.json, not here.
"""

from __future__ import annotations

import argparse
import getpass
import hashlib
import re
import shlex
import socket
import subprocess
import sys
from pathlib import Path

import yaml

_NAME = "tpNseEquity"
_TAG = re.compile(r"^v(\d+)\.(\d+)\.(\d+)$")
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
    "start-configs",
)
_USAGE = "tpNseEquity_deploy.py <hostname> <user> <basepath> [--config <file>]"
_CONFIG_NAME = re.compile(r"^[A-Za-z0-9._-]+\.ya?ml$")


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
chmod u+x "$MODULE/execute" "$MODULE"/deploy/scripts/*.sh
mkdir -p "$MODULE/logs" "$MODULE/records" "$MODULE/run" "$MODULE/start-configs"
if [ ! -f "$MODULE/.env" ] && [ -f "$MODULE/.env.example" ]; then
  cp "$MODULE/.env.example" "$MODULE/.env"
  chmod 600 "$MODULE/.env"
  echo seeded
fi
"""
    if _checked(_shell(script, host, user), "cannot finish the install").strip() == "seeded":
        warn(f"{base}/{_NAME}/.env was created from .env.example; fill in the broker keys")


def install_start_configs(host: str, user: str, base: str, source: Path, config: Path | None) -> str:
    """Refresh default.yaml, copy --config when given, and record which file bounce starts."""
    default = source / "start-configs" / "default.yaml"
    if not default.is_file():
        raise _Failed("missing start-configs/default.yaml")
    dest_dir = f"{base}/{_NAME}/start-configs"
    _write_remote(host, user, f"{dest_dir}/default.yaml", default.read_text(encoding="utf-8"))
    active = "default.yaml"
    if config is not None:
        path = Path(config).expanduser().resolve()
        if not path.is_file():
            raise _Failed(f"missing config {config}")
        name = path.name
        if _CONFIG_NAME.fullmatch(name) is None:
            raise _Failed("config file name must be a .yaml or .yml file")
        text = path.read_text(encoding="utf-8")
        loaded = yaml.safe_load(text)
        if not isinstance(loaded, dict):
            raise _Failed(f"config {path} must be a mapping")
        _write_remote(host, user, f"{dest_dir}/{name}", text)
        active = name
    _write_remote(host, user, f"{dest_dir}/active", active + "\n")
    return active


def _write_remote(host: str, user: str, path: str, text: str) -> None:
    if _is_remote(host, user):
        command = (
            "python3 -c "
            + shlex.quote(
                "import pathlib, sys\n"
                "path = pathlib.Path(sys.argv[1])\n"
                "path.parent.mkdir(parents=True, exist_ok=True)\n"
                "path.write_text(sys.stdin.read())\n"
            )
            + " "
            + shlex.quote(path)
        )
        result = subprocess.run(
            ["ssh", "-o", "BatchMode=yes", "-o", "ConnectTimeout=5", f"{user}@{host}", command],
            input=text,
            capture_output=True,
            text=True,
            check=False,
        )
        _checked(result, f"could not write {path}")
        return
    file = Path(path)
    file.parent.mkdir(parents=True, exist_ok=True)
    file.write_text(text, encoding="utf-8")


def ensure_env(host: str, user: str, base: str, source: Path) -> dict[str, str]:
    """Read the destination .env, prompt, and return the answers. Does not write."""
    fixed, optional, required = _schema(source)
    example_path = source / ".env.example"
    if not example_path.is_file():
        raise _Failed("missing .env.example")
    example = _parse_env(example_path.read_text(encoding="utf-8"))
    existing = _destination_env(host, user, f"{base}/{_NAME}/.env")
    values: dict[str, str] = {}
    for key in fixed:
        value = existing.get(key) or example.get(key, "")
        if not value:
            raise _Failed(f"{key} has no value")
        values[key] = value
    for key in optional:
        current = existing.get(key) or example.get(key, "")
        if not current:
            raise _Failed(f"{key} is missing from .env.example")
        values[key] = _ask(key, current)
    for key in required:
        values[key] = _ask(key, existing.get(key))
    return values


def write_env(host: str, user: str, base: str, values: dict[str, str]) -> None:
    """Replace <base>/tpNseEquity/.env with the prompted values, mode 600."""
    text = "".join(f"{key}={value}\n" for key, value in values.items())
    path = f"{base}/{_NAME}/.env"
    if _is_remote(host, user):
        command = (
            "python3 -c "
            + shlex.quote(
                "import pathlib, sys\n"
                "path = pathlib.Path(sys.argv[1])\n"
                "path.parent.mkdir(parents=True, exist_ok=True)\n"
                "path.write_text(sys.stdin.read())\n"
                "path.chmod(0o600)\n"
            )
            + " "
            + shlex.quote(path)
        )
        result = subprocess.run(
            ["ssh", "-o", "BatchMode=yes", "-o", "ConnectTimeout=5", f"{user}@{host}", command],
            input=text,
            capture_output=True,
            text=True,
            check=False,
        )
        _checked(result, "could not write .env")
        return
    file = Path(path)
    file.parent.mkdir(parents=True, exist_ok=True)
    file.write_text(text, encoding="utf-8")
    file.chmod(0o600)


def _schema(source: Path) -> tuple[list[str], list[str], list[str]]:
    tag = _latest_tag(source)
    path = source / "releases" / tag / "config.yaml"
    if not path.is_file():
        raise _Failed(f"missing releases/{tag}/config.yaml")
    loaded: object = yaml.safe_load(path.read_text(encoding="utf-8"))
    if not isinstance(loaded, dict) or "env" not in loaded:
        raise _Failed(f"releases/{tag}/config.yaml must set env")
    env = loaded["env"]
    if not isinstance(env, dict):
        raise _Failed(f"releases/{tag}/config.yaml env must be a mapping")
    return (
        _names(env.get("fixed"), allow_null=True),
        _names(env.get("optional"), allow_null=True),
        _names(env.get("required"), allow_null=False),
    )


def _names(value: object, allow_null: bool) -> list[str]:
    if value is None and allow_null:
        return []
    if not isinstance(value, list):
        raise _Failed("env names must be a list of strings")
    names: list[str] = []
    for item in value:
        if not isinstance(item, str) or not item.strip():
            raise _Failed("env names must be a list of strings")
        names.append(item.strip())
    return names


def _latest_tag(source: Path) -> str:
    result = subprocess.run(
        ["git", "tag", "--list", "v*"],
        cwd=source,
        capture_output=True,
        text=True,
        check=False,
    )
    _checked(result, f"git tag failed in {source.name}")
    found: list[tuple[tuple[int, int, int], str]] = []
    for line in result.stdout.splitlines():
        tag = line.strip()
        match = _TAG.fullmatch(tag)
        if match is None:
            continue
        key = (int(match.group(1)), int(match.group(2)), int(match.group(3)))
        found.append((key, tag))
    found.sort()
    if not found:
        raise _Failed(f"no release tag in {source.name}")
    return found[-1][1]


def _parse_env(text: str) -> dict[str, str]:
    values: dict[str, str] = {}
    for raw in text.splitlines():
        line = raw.strip()
        if not line or line.startswith("#") or "=" not in line:
            continue
        key, value = line.split("=", 1)
        key = key.strip()
        if key and value.strip():
            values[key] = value.strip()
    return values


def _destination_env(host: str, user: str, path: str) -> dict[str, str]:
    if _is_remote(host, user):
        result = _shell(f"cat {_path(path)}", host, user)
        if result.returncode == 0:
            return _parse_env(result.stdout)
        detail = (result.stderr or "").strip()
        if "No such file" in detail:
            return {}
        _checked(result, f"could not read {path}")
        return {}
    file = Path(path)
    if not file.is_file():
        return {}
    return _parse_env(file.read_text(encoding="utf-8"))


def _ask(key: str, current: str | None) -> str:
    if current:
        entered = input(f"{key} [{current}]: ").strip()
        return entered or current
    while True:
        entered = input(f"{key}: ").strip()
        if entered:
            return entered


def ensure_venv(host: str, user: str, base: str, source: Path) -> None:
    requirements = source / "requirements.txt"
    if not requirements.is_file():
        raise _Failed(f"missing requirements.txt in {source.name}")
    text = requirements.read_text(encoding="utf-8")
    script = venv_script(base, requirement_names(text), requirements_digest(text))
    outcome = _checked(_shell(script, host, user), "venv setup failed").strip().splitlines()
    info("dependencies installed" if outcome and outcome[-1] == "installed" else "dependencies already in place")


def _parse(argv: list[str]) -> argparse.Namespace | None:
    parser = argparse.ArgumentParser(prog="tpNseEquity_deploy.py", add_help=False)
    parser.add_argument("hostname")
    parser.add_argument("user")
    parser.add_argument("basepath")
    parser.add_argument("--config")
    try:
        parsed = parser.parse_args(argv[1:])
    except SystemExit:
        return None
    return parsed


def main(argv: list[str]) -> int:
    parsed = _parse(argv)
    if parsed is None:
        error(f"usage: {_USAGE}")
        return 2
    host, user, basepath = parsed.hostname, parsed.user, parsed.basepath
    source = Path(__file__).resolve().parents[1]
    base = _expand(basepath, _is_remote(host, user))
    config = Path(parsed.config) if parsed.config else None
    try:
        if _is_remote(host, user):
            _checked(_shell("true", host, user), f"cannot reach {user}@{host}")
        ensure_directories(host, user, base)
        values = ensure_env(host, user, base, source)
        sync_files(host, user, base, source)
        finish_files(host, user, base)
        active = install_start_configs(host, user, base, source, config)
        write_env(host, user, base, values)
        ensure_venv(host, user, base, source)
    except _Failed as failure:
        error(str(failure))
        return 1
    except KeyboardInterrupt:
        error("aborted")
        return 1
    info(f"deployed to {user}@{host}:{base}/{_NAME} (bounce config {active})")
    return 0


if __name__ == "__main__":
    raise SystemExit(main(sys.argv))
