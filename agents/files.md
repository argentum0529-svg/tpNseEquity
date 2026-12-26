# Files

Open the file that matches the question. Do not read the whole tree.

| Question | File |
|---|---|
| Process entry and argument check | `main.py` |
| How `execute` finds Python | `execute` |
| YAML fields and subscriber checks | `core/config.py` |
| `.env` and access token loading | `core/env.py` |
| Websocket plant and frames | `client.py` |
| Kite calls | `services/broker.py` |
| Hash, day files, `.pq.part` | `services/recorder.py` |
| `SHUFFLE_OHLC` | `services/shuffle.py` |
| Frequency parsing and dates | `services/util.py` |
| Example instance | `start-configs/default.yaml` |
| Rebuild missing `<hash>.config.json` | `tools/export_config.py` |
| Bounce and kill | `deploy/scripts/bounce.sh`, `deploy/scripts/kill.sh` |
| Deploy and `.env` prompts | `deploy/tpNseEquity_deploy.py` |

Skip `releases/` unless the question is about a past behavior change. Skip `README.md` after `AGENTS.md`; the human README repeats these notes and adds release history.
