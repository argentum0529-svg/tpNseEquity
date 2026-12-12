# tpNseEquity

NSE equity tickerplant. A websocket server that runs one stream, chosen at start, and sends it to every subscriber. It is a dev2deploy `process`: cron jobs bounce and kill it, and it runs from a shared `.venv` that sits next to the module directory.

## Releases

### v1.2.0

Each recording writes a standard config file, `records/<hash>.config.json`, that the simulator reads. Full note: [releases/v1.2.0/Release_Notes.md](releases/v1.2.0/Release_Notes.md).

### v1.1.0

Deploy prompts for the broker keys and sets `need_access_token`. Full note: [releases/v1.1.0/Release_Notes.md](releases/v1.1.0/Release_Notes.md).

### v1.0.0

First dev2deploy release. Full note: [releases/v1.0.0/Release_Notes.md](releases/v1.0.0/Release_Notes.md).

## Run modes

The mode comes from the environment. A real environment variable wins over the same key in `.env`, and `deploy/scripts/run.env` is what the cron script exports.

```text
export RUN_MODE=HISTORICAL TICKS=SHUFFLE_OHLC RECORD=1
python main.py [page.yaml]
```

| Variable | Values | Meaning |
|---|---|---|
| `RUN_MODE` | `HISTORICAL`, `LIVE`, `HISTORICAL_AND_REPLAY` | Required. `HISTORICAL` pulls candles from the broker. `LIVE` streams Kite ticks. `HISTORICAL_AND_REPLAY` replays a recorded date file wherever one exists for the config and pulls the rest from the broker. |
| `TICKS` | empty, `SHUFFLE_OHLC` | With `SHUFFLE_OHLC`, each broker bar is sent as 4 `tick` frames with open, high, low and close in random order, one per quarter of the bar (a daily bar spans 09:15 to 15:30 IST). Replayed rows are never shuffled. Ignored in `LIVE`. |
| `TICKS_SEED` | integer | Makes the shuffle repeatable. When unset, a seed is chosen and logged at start. |
| `RECORD` | `1`/`true`, `0`/`false` | Overrides yaml `recorder`. Recording is refused for `frequency: day`. |

Dates in config, env and file names are `YYYYMMDD`. Older forms (`2024-01-01`, `2024-01-01T00:00:00Z`) are still read. The `time` of every bar and tick stays ISO 8601 with the IST offset, for example `2024-01-02T15:30:00+05:30`.

## One stream for everyone

One producer task runs the stream and every subscriber receives the same frames. The stream (`instruments`, `frequency`, `start`, `end`, `exchange`, `data_stream_frequency`) comes from `default.yaml` or the page, not from the subscriber. A subscribe frame may only narrow `instruments` to a subset. A different `mode`, `frequency`, `start`, `end` or `exchange` gets an `error` frame. To serve live and historical at once, run two instances on different ports (`TP_PORT`, `TP_INSTANCE`).

- `LIVE` starts at process start. `HISTORICAL` starts when the first subscriber connects, or at once when `RECORD` is on. A later joiner misses the earlier bars.
- Historical is lockstep: the producer waits for the slowest subscriber. Live never waits: a subscriber whose queue is full is dropped.
- After a historical run every subscriber gets `end`, and so does anyone connecting later. A new run needs a bounce.

## Recording

`records/tpNseEquity_<hash>_YYYYMMDD.pq`, one file per date. `<hash>` is 8 characters from a SHA-256 of `exchange`, `frequency`, the sorted `instruments`, and the data kind (bars or ticks). `records/hashes.json` maps each hash to its config. `records/<hash>.config.json` describes one recording on its own: `schema_version`, `name`, `hash`, `kind`, `exchange`, `frequency`, `instruments`, `records_dir`, `file_regex` (with a `date` group) and `columns`. The simulator reads this file to follow a recording across its day files. For recordings made before v1.2.0, `python tools/export_config.py records` writes the missing files.

- A date whose file exists for the hash is not recorded again, and a finished file is never changed.
- Recording keeps the raw bar, not the shuffled rows.
- Allowed for `1 minute`, `5 minute`, `15 minutes`, `dynamic` (windows that fall back to `day` are streamed, not recorded) and live ticks.
- An unfinished date lives in `tpNseEquity_<hash>_YYYYMMDD.pq.part/`, a directory of numbered segment files. A restart continues it. The day is finalized into the real file after 15:30 IST, or once a later date starts, or on the next start. SIGTERM flushes the open segment and finalizes only if the day is over.

## Deploy

`d2d deploy process tpNseEquity <host> <user> <path> [basepath]` runs `deploy/tpNseEquity_deploy.py`. It copies the module to `<basepath>/tpNseEquity`, creates `<basepath>/.venv` when it is missing, and installs `requirements.txt` into it when the venv is new, the file changed, or a package is missing.

The script prompts for `BROKER_API_KEY` and `BROKER_API_SECRET`. A value in brackets is the one already in the destination `.env`; Enter keeps it. A blank required answer is refused. `BROKER_NAME` stays `zerodha` and is not prompted. The three lines are written to `<basepath>/tpNseEquity/.env` mode 600. `RUN_MODE`, `TICKS`, and `RECORD` stay in `deploy/scripts/run.env`.

`need_access_token: true` makes dev2deploy register a root job on the broker host. Every 5 minutes that job copies the Zerodha access token to `/home/<user>/.access_token` of the user that runs the process.

Cron (UTC, `deploy/scheduler_config.json`): `deploy/scripts/bounce.sh` at 03:30 Mon to Fri (09:00 IST) and `deploy/scripts/kill.sh` at 10:15 Mon to Fri (15:45 IST). The scripts keep a pid file and a lock per instance under `run/`.

## Tests

```text
python releases/v1.0.0/tests/start_test.py
python releases/v1.1.0/tests/start_test.py
```
