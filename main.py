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
    setup_logging(folder)
    env = Env.load(folder)
    env.require()
    page = Path(sys.argv[1]) if len(sys.argv) > 1 else None
    try:
        config = resolve(load(folder, page), env.values)
    except ValueError as exc:
        raise SystemExit(str(exc)) from exc
    broker = ZerodhaBroker(env.api_key, env.access_token)
    plant = Plant(config, folder, broker=broker)
    asyncio.run(plant.serve())


if __name__ == "__main__":
    main()
