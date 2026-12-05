# Changelog

All notable changes. The format follows [Keep a Changelog](https://keepachangelog.com/en/1.1.0/).

## [0.3.0] — 2026-12-05

Repository polish: see [docs/repo-polish-spec.md](docs/repo-polish-spec.md).

### Added
- README with screenshots, use cases and architecture diagram; [docs/use-cases.md](docs/use-cases.md).
- `nottodo import` / `nottodo export` (and `POST /api/import`, `GET /api/export`): load task lists,
  back up and move between servers. Imports with `external_key` are idempotent.
- [`examples/sample-tasks.json`](examples/sample-tasks.json): sample tasks covering every dimension.
- Deep links in the web UI: `#board/12` opens task T-12, `#explore?x=…&y=…` or `#explore?view=…` opens a plot.
- `scripts/screenshots.py` regenerates the README screenshots from the demo data.
- MIT license, CI (lint, tests on 3.11–3.13, CLI smoke test, Docker build), ruff, contributing guide,
  security policy, issue and PR templates, `.dockerignore`.

### Fixed
- Explore: the jitter that separates overlapping points could shift a point by up to 0.6 instead of
  0.2 (a 4 could look like 3.4), because of a signed-integer overflow in the hash.
- Insights wording ("Tasks you finished had…").

## [0.2.0] — 2026-12-05

The agent platform.

### Added
- `TaskService` core with strict validation, an audit history of every write, and transparent scoring
  (importance, urgency from due date, impact, cost of inaction, quick win, people waiting, hard deadline).
- Decisions (do / schedule / delegate / drop) with rationale; the agent-selected focus list.
- Interfaces: CLI (JSON in/out), MCP over stdio and over Streamable HTTP at `/mcp`, REST with OpenAPI,
  iCalendar feed.
- Web UI: Next up, Board (drag & drop), Matrix, Upcoming, Not-to-do, Explore (any 2 or 3 dimensions,
  saved views), Insights (learning loop from hindsight ratings, overrides, regretted drops).
- `AGENTS.md` onboarding for Claude Code, Codex and other agents; demo data; Dockerfile.

### Removed
- The Streamlit prototype (its Eisenhower plot lives on as the Matrix view).

## [0.1.0]

- Streamlit prototype with an Eisenhower plot.
