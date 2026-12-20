import logging
from collections.abc import Mapping
from pathlib import Path
from typing import Any

import yaml

from services.util import Frequency, as_date, date_text

HISTORICAL = "HISTORICAL"
LIVE = "LIVE"
REPLAY = "HISTORICAL_AND_REPLAY"
RUN_MODES = (HISTORICAL, LIVE, REPLAY)
SHUFFLE_OHLC = "SHUFFLE_OHLC"
TICK_STYLES = (SHUFFLE_OHLC,)
_TRUE = ("1", "true", "yes", "on")
_FALSE = ("", "0", "false", "no", "off")
_STREAM_KEYS = ("mode", "frequency", "exchange", "start", "end")


def load(path: Path) -> dict[str, Any]:
    """Read one instance YAML. The file is the whole plant config."""
    with Path(path).open(encoding="utf-8") as handle:
        document = yaml.safe_load(handle) or {}
    if not isinstance(document, dict):
        raise ValueError("config must be a mapping")
    return document


def resolve(document: Mapping[str, Any], folder: Path) -> dict[str, Any]:
    """Validate the instance YAML and resolve logs_dir and records_dir against the module."""
    config: dict[str, Any] = dict(document)
    config["run_mode"] = _run_mode(document)
    config["mode"] = "live" if config["run_mode"] == LIVE else "historical"
    config["ticks"] = _ticks(document, config["run_mode"])
    config["seed"] = _seed(document)
    config["record"] = _record(document)
    config["logs_dir"] = str(_dir(folder, document.get("logs_dir"), "logs"))
    config["records_dir"] = str(_dir(folder, document.get("records_dir"), "records"))
    config["instruments"] = [str(name).strip() for name in config.get("instruments") or []]
    if not config["instruments"]:
        raise ValueError("instruments must not be empty")
    config["frequency"] = str(config.get("frequency", "dynamic"))
    frequency = Frequency.parse(config["frequency"])
    config["exchange"] = str(config.get("exchange", "NSE"))
    config["start"] = date_text(as_date(config["start"]))
    if config.get("end") not in (None, ""):
        config["end"] = date_text(as_date(config["end"]))
    else:
        config.pop("end", None)
    if config["record"] and config["run_mode"] != LIVE and frequency.interval == "day":
        raise ValueError("record is not allowed with frequency day; use 1 minute, 5 minute, 15 minutes or dynamic")
    return config


def _run_mode(document: Mapping[str, Any]) -> str:
    raw = str(document.get("run_mode", "")).strip().upper()
    if raw not in RUN_MODES:
        raise ValueError(f"run_mode must be one of {', '.join(RUN_MODES)}")
    return raw


def _ticks(document: Mapping[str, Any], run_mode: str) -> str | None:
    raw = str(document.get("ticks") or "").strip().upper()
    if not raw:
        return None
    if raw not in TICK_STYLES:
        raise ValueError(f"ticks must be one of {', '.join(TICK_STYLES)}")
    if run_mode == LIVE:
        logging.getLogger("tpNseEquity").warning("ticks=%s is ignored in LIVE mode", raw)
        return None
    return raw


def _seed(document: Mapping[str, Any]) -> int | None:
    raw = document.get("ticks_seed")
    if raw in (None, ""):
        return None
    try:
        return int(raw)
    except (TypeError, ValueError) as exc:
        raise ValueError("ticks_seed must be an integer") from exc


def _record(document: Mapping[str, Any]) -> bool:
    if "record" in document:
        return _flag(document.get("record"), "record")
    if "recorder" in document:
        return _flag(document.get("recorder"), "recorder")
    return False


def _flag(value: object, name: str) -> bool:
    if isinstance(value, bool):
        return value
    raw = str(value if value is not None else "").strip().lower()
    if raw in _TRUE:
        return True
    if raw in _FALSE:
        return False
    raise ValueError(f"{name} must be 1/true or 0/false")


def _dir(folder: Path, value: object, default: str) -> Path:
    raw = str(value).strip() if value not in (None, "") else default
    path = Path(raw)
    if not path.is_absolute():
        path = Path(folder) / path
    return path.resolve()


def for_subscriber(config: Mapping[str, Any], incoming: Mapping[str, Any]) -> list[str] | None:
    """Check a subscribe config against the process stream.

    Returns the instrument subset to filter this connection to, or None for the full stream.
    """
    for key in _STREAM_KEYS:
        if key not in incoming or incoming[key] in (None, ""):
            continue
        if not _same(key, config.get(key), incoming[key]):
            raise ValueError(f"{key} is fixed by the tickerplant; it runs {config.get(key)}")
    wanted = incoming.get("instruments")
    if wanted is None:
        return None
    if not isinstance(wanted, list) or not all(isinstance(name, str) for name in wanted):
        raise ValueError("instruments must be a list of names")
    allowed = set(config["instruments"])
    unknown = [name for name in wanted if name not in allowed]
    if unknown:
        raise ValueError(f"instruments not in the stream: {', '.join(unknown)}")
    if set(wanted) == allowed:
        return None
    return list(wanted)


def _same(key: str, have: object, want: object) -> bool:
    if key in ("start", "end"):
        if have in (None, ""):
            return True
        try:
            return as_date(have) == as_date(want)
        except ValueError:
            return False
    if key == "mode":
        return str(have).lower() == str(want).lower()
    if key == "exchange":
        return str(have).upper() == str(want).upper()
    return str(have) == str(want)
