# Changelog

All notable changes. The format follows [Keep a Changelog](https://keepachangelog.com/en/1.1.0/).

## [Unreleased]

### Added
- Configurable multi-select `doable_in` dimension ("Where can I do this?"), separate from the
  single-choice `context` field, backed by a reusable `option_lists` table in SQLite with neutral
  defaults (`quiet_focus`, `driving`, `with_child`, `on_the_go`, `waiting_room`, `at_home`).
- Option management (`list_options`, `add_option`, `rename_option`, `delete_option`) across
  `TaskService`, REST `/api/options/{dimension}`, CLI, MCP and a `Manage…` modal in the web UI.
  Renaming an option key migrates existing tasks atomically with audit events.
- `doable_in` (OR semantics, excluding unset) and `doable_in_unset` filters in web UI
  (phone-friendly chip bar + task drawer toggles), REST API, CLI and MCP (including `next_up`).
- Explore support for multi-value dimensions and the `"Where can I do it?"` preset view.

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
- Calendar feed: scheduled slots with a timezone offset keep their exact time (sent as UTC).
- A slot whose start has a timezone and whose end has none (or the reverse) is a validation error, not a 500.
- Parallel requests never see another request's uncommitted changes, and two agents importing the same
  new `external_key` at once create one task instead of one of them failing.
- Dropping a task replaces the rationale of its earlier decision with the reason for dropping it.
- Export and import keep `depends_on` links, also when tasks get new ids.
- Exports contain default values too, so restoring a backup resets fields that changed since.
- Deep links to saved views work when the name contains `&`, `+`, `?` or `%`.
- Upcoming: "Copy link" gives a calendar link that works on servers with an access token.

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
