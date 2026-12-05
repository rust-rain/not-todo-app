## What and why

<!-- What changes, and what problem it solves. Link the requirement (docs/user-requirements.md) or issue. -->

## How it was checked

- [ ] `uv run pytest` passes
- [ ] `uv run ruff check && uv run ruff format --check` pass
- [ ] Behaviour lives in `src/nottodo/service.py`; CLI / MCP / REST / UI only adapt it
- [ ] New task fields: added to `TaskFields`, shown in the drawer, mentioned in `AGENTS.md`
- [ ] UI changed? Screenshots regenerated (`uv run --with playwright python scripts/screenshots.py`)
