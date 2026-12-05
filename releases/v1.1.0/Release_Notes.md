# tpNseEquity v1.1.0

Deploy asks for the broker keys and tells dev2deploy this process needs the broker access token.

## Added

- `need_access_token: true`. After a successful deploy, dev2deploy registers a root job on the broker host. Every 5 minutes that job copies the Zerodha access token to `/home/<user>/.access_token` of the user that runs the process.
- The deploy script prompts for `BROKER_API_KEY` and `BROKER_API_SECRET`. Enter keeps a value already on the host. A blank required answer is refused. `BROKER_NAME` stays `zerodha` and is not prompted. The answers are written to `<basepath>/tpNseEquity/.env` mode 600.

## Unchanged

- Run modes, recording, the bounce and kill cron, and the shared `<basepath>/.venv`.
- `RUN_MODE`, `TICKS`, and `RECORD` still come from `deploy/scripts/run.env`.

## Tests

```bash
python releases/v1.0.0/tests/start_test.py
python releases/v1.1.0/tests/start_test.py
```
