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
_LEGACY_MODES = {"historical": HISTORICAL, "live": LIVE}
_TRUE = ("1", "true", "yes", "on")
_FALSE = ("", "0", "false", "no", "off")
_STREAM_KEYS = ("mode", "frequency", "exchange", "start", "end")


def load(folder: Path, page: Path | None = None) -> dict[str, Any]:
    with (Path(folder) / "default.yaml").open(encoding="utf-8") as handle:
        document: dict[str, Any] = yaml.safe_load(handle) or {}
    if page is None:
        return document
    with Path(page).open(encoding="utf-8") as handle:
        submitted = yaml.safe_load(handle) or {}
    tape = submitted.get("tape") if isinstance(submitted, dict) else None
    if isinstance(tape, dict):
        if tape.get("host"):
            document["host"] = tape["host"]
            document["ip"] = tape["host"]
        if tape.get("port") is not None:
            document["port"] = int(tape["port"])
    return document


def resolve(document: Mapping[str, Any], values: Mapping[str, str]) -> dict[str, Any]:
    """Apply RUN_MODE / TICKS / TICKS_SEED / RECORD over the yaml and validate the result."""
    config: dict[str, Any] = dict(document)
    config["run_mode"] = _run_mode(document, values)
    config["mode"] = "live" if config["run_mode"] == LIVE else "historical"
    config["ticks"] = _ticks(values, config["run_mode"])
    config["seed"] = _seed(values)
    config["record"] = _record(document, values)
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
        raise ValueError("RECORD is not allowed with frequency day; use 1 minute, 5 minute, 15 minutes or dynamic")
    return config


def _run_mode(document: Mapping[str, Any], values: Mapping[str, str]) -> str:
    raw = values.get("RUN_MODE", "").strip().upper()
    if raw:
        if raw not in RUN_MODES:
            raise ValueError(f"RUN_MODE must be one of {', '.join(RUN_MODES)}")
        return raw
    legacy = str(document.get("mode", "")).strip().lower()
    if legacy in _LEGACY_MODES:
        logging.getLogger("tpNseEquity").warning("RUN_MODE is not set; using deprecated yaml mode %s", legacy)
        return _LEGACY_MODES[legacy]
    raise ValueError(f"RUN_MODE must be set to one of {', '.join(RUN_MODES)}")


def _ticks(values: Mapping[str, str], run_mode: str) -> str | None:
    raw = values.get("TICKS", "").strip().upper()
    if not raw:
        return None
    if raw not in TICK_STYLES:
        raise ValueError(f"TICKS must be one of {', '.join(TICK_STYLES)}")
    if run_mode == LIVE:
        logging.getLogger("tpNseEquity").warning("TICKS=%s is ignored in LIVE mode", raw)
        return None
    return raw


def _seed(values: Mapping[str, str]) -> int | None:
    raw = values.get("TICKS_SEED", "").strip()
    if not raw:
        return None
    try:
        return int(raw)
    except ValueError as exc:
        raise ValueError("TICKS_SEED must be an integer") from exc


def _record(document: Mapping[str, Any], values: Mapping[str, str]) -> bool:
    if "RECORD" in values:
        raw = values["RECORD"].strip().lower()
        if raw in _TRUE:
            return True
        if raw in _FALSE:
            return False
        raise ValueError("RECORD must be 1/true or 0/false")
    return bool(document.get("recorder"))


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
