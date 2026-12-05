# CLAUDE.md

Using the app as an agent: read [AGENTS.md](AGENTS.md).

Developing the app:
- Requirements: [docs/user-requirements.md](docs/user-requirements.md) · design: [docs/spec.md](docs/spec.md)
- All behaviour lives in `src/nottodo/service.py`; CLI, MCP, REST and UI are thin adapters. Keep it that way.
- `uv run pytest` must pass. Run the app: `uv run nottodo seed-demo && uv run nottodo serve`.
- New task dimensions: add to `TaskFields` in `models.py` (old JSON rows keep working via defaults),
  show them in the drawer in `web/app.js`, and mention them in AGENTS.md.
