import asyncio
import sys
from pathlib import Path

from client import Plant
from core.config import load, resolve
from core.env import Env
from core.logging import setup_logging
from services.broker import ZerodhaBroker


def main() -> None:
    folder = Path(__file__).resolve().parent
    if len(sys.argv) != 2:
        raise SystemExit(f"usage: {folder / 'execute'} <config>")
    env = Env.load(folder)
    env.require()
    try:
        config = resolve(load(Path(sys.argv[1])), folder)
    except (OSError, ValueError) as exc:
        raise SystemExit(str(exc)) from exc
    setup_logging(Path(config["logs_dir"]))
    broker = ZerodhaBroker(env.api_key, env.access_token)
    plant = Plant(config, folder, broker=broker)
    asyncio.run(plant.serve())


if __name__ == "__main__":
    main()
