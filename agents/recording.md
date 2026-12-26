# Recording

One finished day is one file:

```text
<records_dir>/tpNseEquity_<hash>_YYYYMMDD.pq
```

`<hash>` is 8 characters. It is the SHA-256 of the canonical JSON (`exchange`, `frequency`, sorted `instruments`, `kind`), then base32, lowercased, padding stripped, and cut to 8. Tick recordings use frequency `ticks` in that canonical JSON. The same hash means the same recording identity.

Also written in `records_dir`:

| File | Use |
|---|---|
| `hashes.json` | Hash to config map. |
| `<hash>.config.json` | One recording: `schema_version`, `name`, `hash`, `kind`, `exchange`, `frequency`, `instruments`, `records_dir`, `file_regex`, `columns`. The simulator follows day files from this file. |

`file_regex` has a `date` group. Read finished `.pq` files only.

## Rules

- A date that already has a file for that hash is not recorded again. A finished file is never rewritten.
- Recording stores the raw bar, not shuffled tick rows.
- Allowed frequencies: `1 minute`, `5 minute`, `15 minutes`, `dynamic`, and live ticks. Windows that fall back to `day` are streamed, not recorded.
- An open day is `tpNseEquity_<hash>_YYYYMMDD.pq.part/`, a directory of numbered segments. A restart continues it.
- The day becomes the real `.pq` file after 15:30 IST, when a later date starts, or on the next start. SIGTERM flushes the open segment and finalizes only if the day is over.

Old recordings missing `<hash>.config.json`: `python tools/export_config.py <records_dir>`.
