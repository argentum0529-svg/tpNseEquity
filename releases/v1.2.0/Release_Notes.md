# tpNseEquity v1.2.0

Each recording now describes itself with a standard config file that the simulator reads.

## Added

- `records/<hash>.config.json`, written by `Recorder.register()` next to the day files. It holds the schema version, name, hash, kind, exchange, frequency, instruments, the records folder, the file name pattern (`file_regex`, with a `date` group) and the columns with their types. A file that is already correct is left alone. A recording made before this release gets its file the next time the tickerplant registers.
- `python tools/export_config.py <records_dir>` writes the config file for every hash in an existing `hashes.json`.

## Unchanged

- Day file names, `hashes.json`, run modes, recording, deploy, and the bounce and kill cron.

## Tests

```bash
python releases/v1.0.0/tests/start_test.py
python releases/v1.1.0/tests/start_test.py
python releases/v1.2.0/tests/start_test.py
```
