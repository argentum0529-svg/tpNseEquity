# tpNseEquity v1.0.0

First release under dev2deploy. The module was `tpNseEquity_v1.0.0`; the version is no longer part of its name.

## Added

- `RUN_MODE` (`HISTORICAL`, `LIVE`, `HISTORICAL_AND_REPLAY`), `TICKS=SHUFFLE_OHLC`, `TICKS_SEED` and `RECORD`, read from the environment and then `.env`.
- `HISTORICAL_AND_REPLAY`: for each date, replay the recorded file for the config hash if there is one, otherwise fetch from the broker. Consecutive missing dates are fetched as one range.
- `SHUFFLE_OHLC`: a bar becomes 4 `tick` frames in random open/high/low/close order, one per quarter of the bar.
- Per-date recording `records/tpNseEquity_<hash>_YYYYMMDD.pq` with `records/hashes.json`, resume across bounces through a `.pq.part` segment directory, and finalize after 15:30 IST.
- d2d process files: `deploy/tpNseEquity_deploy.py`, `deploy/scripts/bounce.sh`, `deploy/scripts/kill.sh`, `deploy/scheduler_config.json`, `requirements.txt`, `mypy.ini`.

## Changed

- RUN_MODE is authoritative and the process runs one shared stream. A subscriber can only narrow `instruments`; any other differing stream setting gets an `error` frame. Previously each subscriber chose its own mode, range and frequency.
- Recording belongs to the producer. The first subscriber no longer takes it over, and the old single `records/tpNseEquity_v1.0.0.pq` file is gone.
- Historical fetching goes chunk by chunk with all instruments in each chunk, and rows are sent in time order. Before, it went instrument by instrument over the whole range.
- Config, env and file-name dates are `YYYYMMDD`. `YYYY-MM-DD` and `...Z` timestamps are still accepted on input. `time` on bars and ticks is unchanged.
- `default.yaml`: no `mode`, `start: "20050101"`, `recorder: false`. The yaml `mode` is read only as a deprecated fallback when `RUN_MODE` is unset.
- The virtual environment is `<basepath>/.venv`, beside the module, not inside it. `pyproject.toml` and `uv.lock` are replaced by `requirements.txt`.
- Tests moved to `releases/v1.0.0/tests` as unittest.

## Not in this release

- No guard for recording a day that is only partly complete beyond the 15:30 IST rule.
- No adjustment of recorded prices for splits or bonuses.
- No authentication on the websocket.
