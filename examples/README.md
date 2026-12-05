# Examples

| File | What it is |
|---|---|
| [`sample-tasks.json`](sample-tasks.json) | Ten realistic tasks covering every dimension: email, calendar and earnings imports, a delegated task, a dropped one, a task waiting on someone else. |

Load them into your local store, or into a server with `NOTTODO_URL` set:

```bash
uv run nottodo import examples/sample-tasks.json --actor me
```

Every task has an `external_key` (`example:*`), so running the import twice updates instead of
duplicating. The format is the same one `nottodo export` writes: a list of task objects, or
`{"tasks": [...]}`. Field names and allowed values: `uv run nottodo schema`.

The dates are fixed (early 2027). For a board whose dates are always relative to today, use
`uv run nottodo seed-demo` instead.
