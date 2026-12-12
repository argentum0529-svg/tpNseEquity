"""python tools/export_config.py <records_dir>: write <hash>.config.json for every hash in hashes.json."""

import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from services.recorder import BARS, TICKS, config_document, config_file_name  # noqa: E402


def export(folder: Path) -> list[Path]:
    mapping = json.loads((folder / "hashes.json").read_text(encoding="utf-8") or "{}")
    written: list[Path] = []
    for digest, canonical_config in sorted(mapping.items()):
        frequency = str(canonical_config["frequency"])
        kind = str(canonical_config.get("kind", TICKS if frequency == TICKS else BARS))
        document = config_document(canonical_config, digest, kind)
        target = folder / config_file_name(digest)
        target.write_text(json.dumps(document, indent=2, sort_keys=True), encoding="utf-8")
        written.append(target)
    return written


def main(argv: list[str]) -> int:
    if len(argv) != 2:
        print("usage: python tools/export_config.py <records_dir>")
        return 2
    for path in export(Path(argv[1])):
        print(f"wrote {path.name}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main(sys.argv))
