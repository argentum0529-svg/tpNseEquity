# DAG

This process is long-running. A DAG node starts it; it does not finish when the first bar is sent.

## Node

- Command: `<module>/execute` plus one instance YAML.
- Put the YAML in the build `inputs/`. Do not point the node at `outputs/`.
- Give the node its own `port`, `logs_dir`, and `records_dir` when another instance is already running.
- Two streams are two nodes, two YAML files, two ports, and two record directories.
- Do not pass broker keys or the access token as arguments, env in the DAG, or files in `inputs/`. They are already on the host. See `agents/secrets.md`.
- A historical run with `record: true` writes day files under `records_dir`. Downstream nodes should consume the finished `.pq` files and `<hash>.config.json`, not `.pq.part/` directories.

## Placement

Run the node on the machine that has the module, `.venv`, `.env`, and `~/.access_token`. Set `placement.host` to that machine. `placement.mode: local` matches `execute`, which is a host process, not a container entrypoint.

## What the node does not do

- It does not choose the stream from a subscriber message.
- It does not deploy the module. Deploy stays `d2d deploy process tpNseEquity ...`.
- Cron bounce and kill (`deploy/scripts/bounce.sh`, `deploy/scripts/kill.sh`) manage the deployed instance. A DAG-started instance is separate unless the YAML and port are the same ones cron owns.
