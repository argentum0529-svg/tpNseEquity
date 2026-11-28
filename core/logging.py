import logging
import sys
from pathlib import Path

_COLOR = {
    logging.INFO: "\033[32m",
    logging.WARNING: "\033[33m",
    logging.ERROR: "\033[31m",
}
_RESET = "\033[0m"
_COMPONENT = "tpNseEquity"


class _LineFormatter(logging.Formatter):
    def __init__(self, color: bool) -> None:
        super().__init__()
        self.color = color

    def format(self, record: logging.LogRecord) -> str:
        line = f"[{_COMPONENT}] {record.levelname} {record.getMessage()}"
        code = _COLOR.get(record.levelno)
        if self.color and code is not None:
            return f"{code}{line}{_RESET}"
        return line


def setup_logging(folder: Path) -> logging.Logger:
    log_dir = Path(folder) / "logs"
    log_dir.mkdir(parents=True, exist_ok=True)
    logger = logging.getLogger("tpNseEquity")
    for handler in list(logger.handlers):
        logger.removeHandler(handler)
        handler.close()
    stream = logging.StreamHandler(sys.stderr)
    stream.setFormatter(_LineFormatter(color=sys.stderr.isatty()))
    file = logging.FileHandler(log_dir / "tpNseEquity.log", encoding="utf-8")
    file.setFormatter(_LineFormatter(color=False))
    logger.addHandler(stream)
    logger.addHandler(file)
    logger.setLevel(logging.DEBUG)
    logger.propagate = False
    return logger
