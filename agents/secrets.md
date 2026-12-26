# Secrets

Never copy secret values into a prompt, catalog brief, DAG file, or commit.

| Secret | Where it lives | Who reads it |
|---|---|---|
| `BROKER_NAME`, `BROKER_API_KEY`, `BROKER_API_SECRET` | `<module>/.env` | `core/env.py` at start. Real environment variables override the file. |
| Zerodha access token | `~/.access_token` of the user that runs the process | `core/env.py`. Missing token exits with `missing access token`. |

`.env` is gitignored. `.env.example` lists the key names only. `BROKER_NAME` must be `zerodha`.

Deploy writes `.env` mode 600 on the target. It does not put those values in git. `need_access_token: true` makes dev2deploy copy the access token onto the host every 5 minutes. The catalog and the agent brief store the locations, not the contents.
