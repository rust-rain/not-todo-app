# Contributing

Thanks for helping! Humans and agents are both welcome to contribute; the rules are the same.

## Setup

```bash
uv sync                       # Python ≥ 3.11, installs dev tools too
uv run nottodo seed-demo      # demo board
uv run nottodo serve --reload # http://127.0.0.1:8765
```

## The one architecture rule

All behaviour lives in [`src/nottodo/service.py`](src/nottodo/service.py) (`TaskService`).
The CLI, MCP server, REST API and web UI are thin adapters over it, so every interface behaves
the same. If you find yourself writing logic in `cli.py`, `mcp_server.py` or `api.py`, move it
into the service.

| Change | Where |
|---|---|
| New task dimension | `TaskFields` in `models.py` (old rows keep working via defaults) → drawer in `web/app.js` → `AGENTS.md` |
| Scoring | `scoring.py` (weights are shown in the UI and in `schema`) |
| New plot dimension | `NUMERIC_DIMENSIONS` / `CATEGORICAL_DIMENSIONS` in `models.py` (add to `MULTI_VALUE_DIMENSIONS` for list fields) |
| Configurable option list | `DEFAULT_OPTION_LISTS` in `models.py` → stored once in SQLite `option_lists` (managed via `list_options` / `add_option` / `rename_option` / `delete_option`) |
| Learning-loop statistics | `insights.py` |
| New agent tool | service method → `backend.py` (Local + Http) → `mcp_server.py` / `cli.py` / `api.py` |

Read the [spec](docs/spec.md) before larger changes, and add the requirement to
[user-requirements.md](docs/user-requirements.md) if it is new.

## Before you open a pull request

```bash
uv run ruff check && uv run ruff format --check
uv run pytest
```

If the UI changed, regenerate the README screenshots (headless Chromium via Playwright):

```bash
uv run --with playwright playwright install chromium   # once
uv run --with playwright python scripts/screenshots.py
```

Keep commits focused and describe *why* in the message. CI runs lint, tests on Python
3.11–3.13, a CLI smoke test with the sample data, and a Docker build.
