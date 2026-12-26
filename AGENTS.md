# tpNseEquity

NSE equity tickerplant. One process, one stream, every subscriber gets that stream. Start it with `execute` and one YAML. Do not load `README.md`, release notes, or tests unless a note below sends you there.

## Read next

| Task | File |
|---|---|
| Start, YAML fields, two instances | `agents/start.md` |
| Day files, hash, `<hash>.config.json` | `agents/recording.md` |
| Draft an executor DAG that runs this process | `agents/dag.md` |
| Where secrets live | `agents/secrets.md` |
| Which source file to open | `agents/files.md` |

## Start

```text
./execute start-configs/default.yaml
./execute /path/to/instance.yaml
```

The YAML is the whole instance. Relative `logs_dir` and `records_dir` resolve against this module directory. Two streams means two `execute` processes, two YAML files, two ports, and two record directories.

## Do not

- Put `.env` or `~/.access_token` into a prompt, catalog brief, or DAG file.
- Change `frequency`, `exchange`, `start`, `end`, or `mode` from a subscriber. Those are fixed by the YAML. A subscriber may only narrow `instruments`.
- Record `frequency: day`.
- Treat a `.pq.part/` directory as a finished day file.
