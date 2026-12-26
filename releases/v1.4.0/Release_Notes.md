# tpNseEquity v1.4.0

Adds agent notes. Runtime, deploy, recording, and cron are unchanged.

## Added

- `AGENTS.md` is the first file an agent should read.
- `agents/start.md`, `agents/recording.md`, `agents/dag.md`, `agents/secrets.md`, and `agents/files.md` hold the matching details.
- `README.md` points agents at `AGENTS.md`.

## Unchanged

- `execute <config>`, instance YAML, websocket protocol, day files, `<hash>.config.json`, broker `.env` prompts, access-token sync, and cron times.

## Tests

```bash
python releases/v1.0.0/tests/start_test.py
python releases/v1.1.0/tests/start_test.py
python releases/v1.2.0/tests/start_test.py
python releases/v1.3.0/tests/start_test.py
python releases/v1.4.0/tests/start_test.py
```
