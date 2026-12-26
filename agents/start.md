# Start

`execute <config>` is the only start command. It runs `main.py` with that YAML. `main.py` loads `.env` and `~/.access_token`, resolves the YAML, then serves the websocket.

## Required YAML

| Field | Values | Meaning |
|---|---|---|
| `run_mode` | `HISTORICAL`, `LIVE`, `HISTORICAL_AND_REPLAY` | Required. `HISTORICAL` pulls candles. `LIVE` streams Kite ticks. `HISTORICAL_AND_REPLAY` replays a recorded day file when one exists and pulls the rest from the broker. |
| `instruments` | non-empty list | The stream. A subscriber can request a subset, not extra names. |
| `frequency` | `1 minute`, `5 minute`, `15 minutes`, `dynamic`, `day` | Default `dynamic`. `day` cannot be recorded. |
| `exchange` | default `NSE` | Uppercased when compared. |
| `start` | `YYYYMMDD` | Older `2024-01-01` and ISO forms are still accepted. |
| `host`, `ip`, `port` | bind | Default config binds `127.0.0.1:7001`. |

## Optional YAML

| Field | Meaning |
|---|---|
| `end` | Inclusive end date. Omit to leave the stream open. |
| `record` | Default false when omitted. Refused for `frequency: day` unless `run_mode` is `LIVE`. |
| `logs_dir` | Default `logs`. Holds `tpNseEquity.log`. |
| `records_dir` | Default `records`. Day files and replay reads. |
| `ticks` | Empty or `SHUFFLE_OHLC`. Shuffle turns each broker bar into 4 tick frames. Ignored in `LIVE`. Replay rows are never shuffled. |
| `ticks_seed` | Integer. Omit and a seed is chosen and logged. |
| `data_stream_frequency` | Pacing for the historical stream. |

Dates in file names are `YYYYMMDD`. Bar and tick `time` values are ISO 8601 with an IST offset, for example `2024-01-02T15:30:00+05:30`.

## One stream

- `LIVE` starts when the process starts.
- `HISTORICAL` starts on the first subscriber, or immediately when `record` is on. A late joiner misses earlier bars.
- Historical waits for the slowest subscriber. Live drops a subscriber whose queue is full.
- After a historical run every subscriber gets `end`, including anyone who connects later. A new run needs a new process.

Shipped example: `start-configs/default.yaml`.
