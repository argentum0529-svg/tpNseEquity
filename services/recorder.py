import base64
import hashlib
import json
import os
import shutil
from collections.abc import Callable, Iterable, Mapping
from datetime import date, datetime
from pathlib import Path
from typing import Any

import pyarrow as pa
import pyarrow.parquet as pq

from services.util import DATE_FORMAT, SESSION_CLOSE, Row, date_text, ist_now, row_date

NAME = "tpNseEquity"
BARS = "bars"
TICKS = "ticks"
BAR_COLUMNS = ("instrument", "exchange", "time", "open", "high", "low", "close", "volume")
TICK_COLUMNS = ("instrument", "exchange", "time", "price", "quantity", "volume", "average_price", "depth")
FLUSH_ROWS = 5000
CONFIG_SCHEMA_VERSION = 1
_TICK_BATCH = FLUSH_ROWS
_HASH_LENGTH = 8
_PART = ".pq.part"


def canonical(exchange: str, frequency: str, instruments: Iterable[str], kind: str) -> dict[str, Any]:
    """The part of the config that decides which recorded file is reusable."""
    return {
        "exchange": exchange.upper(),
        "frequency": "ticks" if kind == TICKS else frequency,
        "instruments": sorted(instruments),
        "kind": kind,
    }


def config_hash(config: Mapping[str, Any]) -> str:
    text = json.dumps(config, sort_keys=True, separators=(",", ":"))
    digest = hashlib.sha256(text.encode("utf-8")).digest()
    return base64.b32encode(digest).decode("ascii").lower().rstrip("=")[:_HASH_LENGTH]


def file_name(digest: str, day: date) -> str:
    return f"{NAME}_{digest}_{day.strftime(DATE_FORMAT)}.pq"


def config_file_name(digest: str) -> str:
    return f"{digest}.config.json"


def config_document(config: Mapping[str, Any], digest: str, kind: str) -> dict[str, Any]:
    """The standard description of one recording, read by the simulator."""
    columns = TICK_COLUMNS if kind == TICKS else BAR_COLUMNS
    return {
        "schema_version": CONFIG_SCHEMA_VERSION,
        "name": NAME,
        "hash": digest,
        "kind": kind,
        "exchange": config["exchange"],
        "frequency": config["frequency"],
        "instruments": list(config["instruments"]),
        "records_dir": ".",
        "file_regex": f"^{NAME}_{digest}_(?P<date>\\d{{8}})\\.pq$",
        "columns": [{"name": name, "type": "string"} for name in columns],
    }


def day_over(day: date, now: datetime) -> bool:
    today = now.date()
    if day < today:
        return True
    return day == today and (now.hour, now.minute) >= SESSION_CLOSE


class Recorder:
    """Records one config hash into records/tpNseEquity_<hash>_YYYYMMDD.pq, one file per date.

    Parquet cannot be appended, so an unfinished date lives in a .pq.part directory of numbered
    segment files. A restart continues that directory; day end streams it into the real file.
    """

    def __init__(self, folder: Path | str, config: Mapping[str, Any], kind: str, now: Callable[[], datetime] = ist_now) -> None:
        records_dir = config.get("records_dir")
        self.dir = Path(str(records_dir)) if records_dir not in (None, "") else Path(folder) / "records"
        self.kind = kind
        self.config = canonical(config["exchange"], config["frequency"], config["instruments"], kind)
        self.hash = config_hash(self.config)
        self.columns = TICK_COLUMNS if kind == TICKS else BAR_COLUMNS
        self._now = now
        self._buffer: dict[date, list[Row]] = {}
        self._state: dict[date, bool] = {}
        self._latest: date | None = None

    def register(self) -> None:
        self.dir.mkdir(parents=True, exist_ok=True)
        path = self.dir / "hashes.json"
        mapping: dict[str, Any] = {}
        if path.is_file():
            mapping = json.loads(path.read_text(encoding="utf-8") or "{}")
        if self.hash in mapping:
            if mapping[self.hash] != self.config:
                raise ValueError(f"hash {self.hash} is already registered for a different config")
            self.write_config()
            return
        mapping[self.hash] = self.config
        temp = path.with_name(path.name + ".tmp")
        temp.write_text(json.dumps(mapping, indent=2, sort_keys=True), encoding="utf-8")
        os.replace(temp, path)
        self.write_config()

    def write_config(self) -> None:
        """Write records/<hash>.config.json. An unchanged file is left alone."""
        text = json.dumps(config_document(self.config, self.hash, self.kind), indent=2, sort_keys=True)
        path = self.dir / config_file_name(self.hash)
        if path.is_file() and path.read_text(encoding="utf-8") == text:
            return
        temp = path.with_name(path.name + ".tmp")
        temp.write_text(text, encoding="utf-8")
        os.replace(temp, path)

    def final_path(self, day: date) -> Path:
        return self.dir / file_name(self.hash, day)

    def part_path(self, day: date) -> Path:
        return self.dir / (file_name(self.hash, day) + ".part")

    def has(self, day: date) -> bool:
        if day not in self._state:
            self._state[day] = self.final_path(day).is_file()
        return self._state[day]

    def add(self, rows: Iterable[Row]) -> None:
        newest: date | None = None
        for row in rows:
            day = row_date(row)
            if self.has(day):
                continue
            bucket = self._buffer.setdefault(day, [])
            bucket.append(row)
            if len(bucket) >= FLUSH_ROWS:
                self._flush_day(day)
            if newest is None or day > newest:
                newest = day
        if newest is None:
            return
        previous = self._latest
        if previous is None or newest > previous:
            self._latest = newest
            if previous is not None:
                self.finalize_ready()

    def flush(self) -> None:
        for day in list(self._buffer):
            self._flush_day(day)

    def _flush_day(self, day: date) -> None:
        rows = self._buffer.pop(day, [])
        if not rows:
            return
        part = self.part_path(day)
        part.mkdir(parents=True, exist_ok=True)
        number = max((int(item.stem) for item in part.glob("*.pq")), default=0) + 1
        target = part / f"{number:04d}.pq"
        temp = part / f"{number:04d}.tmp"
        data = {name: [_cell(row.get(name, "")) for row in rows] for name in self.columns}
        schema = pa.schema([(name, pa.string()) for name in self.columns])
        pq.write_table(pa.table(data, schema=schema), temp)
        os.replace(temp, target)

    def finalize_ready(self) -> list[date]:
        """Flush, then turn every unfinished date whose trading day is over into its real file."""
        self.flush()
        done: list[date] = []
        if not self.dir.is_dir():
            return done
        now = self._now()
        for part in sorted(self.dir.glob(f"{NAME}_{self.hash}_*{_PART}")):
            day = _part_date(part)
            if day is not None and day_over(day, now):
                self.finalize(day)
                done.append(day)
        return done

    def finalize(self, day: date) -> None:
        part = self.part_path(day)
        final = self.final_path(day)
        if final.is_file():
            shutil.rmtree(part, ignore_errors=True)
            self._state[day] = True
            return
        segments = sorted(part.glob("*.pq"))
        if not segments:
            shutil.rmtree(part, ignore_errors=True)
            return
        temp = final.with_name(final.name + ".tmp")
        schema = pa.schema([(name, pa.string()) for name in self.columns])
        seen: set[tuple[str, str]] = set()
        with pq.ParquetWriter(temp, schema) as writer:
            for segment in segments:
                table = pq.read_table(segment, schema=schema)
                if self.kind == BARS:
                    table = _without_repeats(table, seen)
                if table.num_rows:
                    writer.write_table(table)
        os.replace(temp, final)
        shutil.rmtree(part, ignore_errors=True)
        self._state[day] = True

    def close(self) -> None:
        if self.dir.is_dir() or self._buffer:
            self.finalize_ready()


class Archive:
    """Finds and reads finalized date files for replay."""

    def __init__(self, folder: Path | str, config: Mapping[str, Any]) -> None:
        records_dir = config.get("records_dir")
        self.dir = Path(str(records_dir)) if records_dir not in (None, "") else Path(folder) / "records"
        self.hashes = [
            config_hash(canonical(config["exchange"], config["frequency"], config["instruments"], kind))
            for kind in (BARS, TICKS)
        ]

    def find(self, day: date) -> Path | None:
        for digest in self.hashes:
            path = self.dir / file_name(digest, day)
            if path.is_file():
                return path
        return None

    @staticmethod
    def read(path: Path) -> list[Row]:
        rows: list[Row] = []
        for record in pq.read_table(path).to_pylist():
            row: Row = {key: value for key, value in record.items() if value not in (None, "")}
            depth = row.get("depth")
            if isinstance(depth, str):
                row["depth"] = json.loads(depth)
            rows.append(row)
        return rows


def _part_date(part: Path) -> date | None:
    stamp = part.name[: -len(_PART)].rsplit("_", 1)[-1]
    try:
        return datetime.strptime(stamp, DATE_FORMAT).date()
    except ValueError:
        return None


def _without_repeats(table: Any, seen: set[tuple[str, str]]) -> Any:
    keep: list[bool] = []
    for instrument, moment in zip(table.column("instrument").to_pylist(), table.column("time").to_pylist(), strict=True):
        key = (instrument, moment)
        keep.append(key not in seen)
        seen.add(key)
    if all(keep):
        return table
    return table.filter(pa.array(keep))


def _cell(value: object) -> str:
    if isinstance(value, (dict, list)):
        return json.dumps(value)
    if value is None:
        return ""
    return str(value)


__all__ = [
    "BARS",
    "BAR_COLUMNS",
    "CONFIG_SCHEMA_VERSION",
    "FLUSH_ROWS",
    "NAME",
    "TICKS",
    "TICK_COLUMNS",
    "Archive",
    "Recorder",
    "canonical",
    "config_document",
    "config_file_name",
    "config_hash",
    "date_text",
    "day_over",
    "file_name",
]
