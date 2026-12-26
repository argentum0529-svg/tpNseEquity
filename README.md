# tpNseEquity

Agents: start at [AGENTS.md](AGENTS.md), then open only the matching file under [agents/](agents/).

NSE equity tickerplant. A websocket server that runs one stream, chosen at start, and sends it to every subscriber. It is a dev2deploy `process`: cron jobs bounce and kill it, and it runs from a shared `.venv` that sits next to the module directory.

## Releases

### v1.4.0

Agent notes live in `AGENTS.md` and `agents/`. Runtime is unchanged. Full note: [releases/v1.4.0/Release_Notes.md](releases/v1.4.0/Release_Notes.md).

### v1.3.0

Each instance starts from one YAML. `execute <config>` is the start command, and deploy can copy a chosen config into `start-configs/`. Full note: [releases/v1.3.0/Release_Notes.md](releases/v1.3.0/Release_Notes.md).

### v1.2.0

Each recording writes a standard config file, `records/<hash>.config.json`, that the simulator reads. Full note: [releases/v1.2.0/Release_Notes.md](releases/v1.2.0/Release_Notes.md).

### v1.1.0

Deploy prompts for the broker keys and sets `need_access_token`. Full note: [releases/v1.1.0/Release_Notes.md](releases/v1.1.0/Release_Notes.md).

### v1.0.0

First dev2deploy release. Full note: [releases/v1.0.0/Release_Notes.md](releases/v1.0.0/Release_Notes.md).

## Start

```text
./execute start-configs/default.yaml
./execute /path/to/live.yaml
```

The YAML is the whole instance config: bind, stream, `run_mode`, `ticks`, `ticks_seed`, `record`, `logs_dir`, and `records_dir`. Relative log and record paths resolve against the module directory. Broker keys stay in `.env`. The access token stays in `~/.access_token`.

Two instances are two `execute` calls with two YAML files, different ports, and different log and record directories.

| Field | Values | Meaning |
|---|---|---|
| `run_mode` | `HISTORICAL`, `LIVE`, `HISTORICAL_AND_REPLAY` | Required. `HISTORICAL` pulls candles from the broker. `LIVE` streams Kite ticks. `HISTORICAL_AND_REPLAY` replays a recorded date file wherever one exists for the config and pulls the rest from the broker. |
| `ticks` | empty, `SHUFFLE_OHLC` | With `SHUFFLE_OHLC`, each broker bar is sent as 4 `tick` frames with open, high, low and close in random order, one per quarter of the bar (a daily bar spans 09:15 to 15:30 IST). Replayed rows are never shuffled. Ignored in `LIVE`. |
| `ticks_seed` | integer | Makes the shuffle repeatable. When unset, a seed is chosen and logged at start. |
| `record` | `true`/`false` | Recording is refused for `frequency: day`. |
| `logs_dir` | path | Where `tpNseEquity.log` is written. Default `logs`. |
| `records_dir` | path | Where day files are written, and where replay reads them from. Default `records`. |

Dates in config and file names are `YYYYMMDD`. Older forms (`2024-01-01`, `2024-01-01T00:00:00Z`) are still read. The `time` of every bar and tick stays ISO 8601 with the IST offset, for example `2024-01-02T15:30:00+05:30`.

The shipped default is [start-configs/default.yaml](start-configs/default.yaml).

## One stream for everyone

One producer task runs the stream and every subscriber receives the same frames. The stream (`instruments`, `frequency`, `start`, `end`, `exchange`, `data_stream_frequency`) comes from the instance YAML, not from the subscriber. A subscribe frame may only narrow `instruments` to a subset. A different `mode`, `frequency`, `start`, `end` or `exchange` gets an `error` frame. To serve live and historical at once, run two instances with two configs.

- `LIVE` starts at process start. `HISTORICAL` starts when the first subscriber connects, or at once when `record` is on. A later joiner misses the earlier bars.
- Historical is lockstep: the producer waits for the slowest subscriber. Live never waits: a subscriber whose queue is full is dropped.
- After a historical run every subscriber gets `end`, and so does anyone connecting later. A new run needs a bounce.

## Recording

Day files are `<records_dir>/tpNseEquity_<hash>_YYYYMMDD.pq`, one file per date. `<hash>` is 8 characters from a SHA-256 of `exchange`, `frequency`, the sorted `instruments`, and the data kind (bars or ticks). `<records_dir>/hashes.json` maps each hash to its config. `<records_dir>/<hash>.config.json` describes one recording on its own: `schema_version`, `name`, `hash`, `kind`, `exchange`, `frequency`, `instruments`, `records_dir`, `file_regex` (with a `date` group) and `columns`. The simulator reads this file to follow a recording across its day files. For recordings made before v1.2.0, `python tools/export_config.py records` writes the missing files.

- A date whose file exists for the hash is not recorded again, and a finished file is never changed.
- Recording keeps the raw bar, not the shuffled rows.
- Allowed for `1 minute`, `5 minute`, `15 minutes`, `dynamic` (windows that fall back to `day` are streamed, not recorded) and live ticks.
- An unfinished date lives in `tpNseEquity_<hash>_YYYYMMDD.pq.part/`, a directory of numbered segment files. A restart continues it. The day is finalized into the real file after 15:30 IST, or once a later date starts, or on the next start. SIGTERM flushes the open segment and finalizes only if the day is over.

## Deploy

```text
d2d deploy process tpNseEquity <host> <user> <path> [basepath]
d2d deploy process tpNseEquity <host> <user> <path> [basepath] --config /path/to/live.yaml
```

`deploy/tpNseEquity_deploy.py` copies the module to `<basepath>/tpNseEquity`, creates `<basepath>/.venv` when it is missing, and installs `requirements.txt` into it when the venv is new, the file changed, or a package is missing. It always installs `start-configs/default.yaml`. `--config` copies that file to `<basepath>/tpNseEquity/start-configs/<filename>` and records it as the bounce config. Without `--config`, bounce uses `start-configs/default.yaml`. Previously copied files in `start-configs/` are kept.

The script prompts for `BROKER_API_KEY` and `BROKER_API_SECRET`. A value in brackets is the one already in the destination `.env`; Enter keeps it. A blank required answer is refused. `BROKER_NAME` stays `zerodha` and is not prompted. The three lines are written to `<basepath>/tpNseEquity/.env` mode 600.

`need_access_token: true` makes dev2deploy register a root job on the broker host. Every 5 minutes that job copies the Zerodha access token to `/home/<user>/.access_token` of the user that runs the process.

Cron (UTC, `deploy/scheduler_config.json`): `deploy/scripts/bounce.sh` at 03:30 Mon to Fri (09:00 IST) and `deploy/scripts/kill.sh` at 10:15 Mon to Fri (15:45 IST). Bounce starts `execute` with the recorded config, or with `start-configs/default.yaml`. The scripts keep a pid file and a lock per instance under `run/`. Extra instances are started with `execute` and are not managed by that cron pair.

## Tests

```text
python releases/v1.0.0/tests/start_test.py
python releases/v1.1.0/tests/start_test.py
python releases/v1.2.0/tests/start_test.py
python releases/v1.3.0/tests/start_test.py
python releases/v1.4.0/tests/start_test.py
```
