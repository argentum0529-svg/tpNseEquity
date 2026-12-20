# tpNseEquity v1.3.0

Each instance now starts from one YAML. Logs, records, run mode, and the stream all come from that file.

## Added

- `execute <config>` at the module root starts the plant with that instance file.
- `start-configs/default.yaml` is the default instance config.
- `d2d deploy process tpNseEquity ... --config <file>` copies the file into `<basepath>/tpNseEquity/start-configs/` and records it as the bounce config. Without `--config`, bounce uses `start-configs/default.yaml`.
- `logs_dir` and `records_dir` in the instance YAML. Relative paths resolve against the module directory.

## Changed

- `python main.py` now requires the config path. `default.yaml` at the module root, the page overlay, `RUN_MODE`, `TICKS`, `TICKS_SEED`, `RECORD`, and `deploy/scripts/run.env` are no longer the start path.
- Bounce starts `execute` with the recorded config. Kill stops that same instance.

## Unchanged

- Websocket protocol, day file names, `<hash>.config.json` (`records_dir: "."` next to the day files), broker `.env` prompts, access-token sync, and cron times.

## Tests

```bash
python releases/v1.0.0/tests/start_test.py
python releases/v1.1.0/tests/start_test.py
python releases/v1.2.0/tests/start_test.py
python releases/v1.3.0/tests/start_test.py
```
