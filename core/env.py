import os
from collections.abc import Mapping
from pathlib import Path

KEYS = (
    "BROKER_NAME",
    "BROKER_API_KEY",
    "BROKER_API_SECRET",
    "RUN_MODE",
    "TICKS",
    "TICKS_SEED",
    "RECORD",
)


class Env:
    def __init__(
        self,
        broker_name: str,
        api_key: str,
        api_secret: str,
        access_token: str,
        values: Mapping[str, str] | None = None,
    ) -> None:
        self.broker_name = broker_name
        self.api_key = api_key
        self.api_secret = api_secret
        self.access_token = access_token
        self.values: dict[str, str] = dict(values or {})

    @classmethod
    def load(
        cls,
        folder: Path,
        token_path: Path | None = None,
        environ: Mapping[str, str] | None = None,
    ) -> "Env":
        """Read .env, then let real environment variables win over it."""
        values = _parse_env(Path(folder) / ".env")
        real = os.environ if environ is None else environ
        for key in KEYS:
            if key in real:
                values[key] = real[key].strip()
        path = token_path if token_path is not None else Path.home() / ".access_token"
        token = path.read_text(encoding="utf-8").strip() if path.is_file() else ""
        return cls(
            broker_name=values.get("BROKER_NAME", ""),
            api_key=values.get("BROKER_API_KEY", ""),
            api_secret=values.get("BROKER_API_SECRET", ""),
            access_token=token,
            values=values,
        )

    def require(self) -> None:
        if self.broker_name != "zerodha":
            raise SystemExit("BROKER_NAME must be zerodha")
        if not self.access_token:
            raise SystemExit("missing access token")


def _parse_env(path: Path) -> dict[str, str]:
    if not path.is_file():
        return {}
    values: dict[str, str] = {}
    for line in path.read_text(encoding="utf-8").splitlines():
        text = line.strip()
        if not text or text.startswith("#") or "=" not in text:
            continue
        key, value = text.split("=", 1)
        values[key.strip()] = value.strip()
    return values
