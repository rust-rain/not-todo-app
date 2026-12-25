# Spec — Repository polish (v0.3)

Goal: someone landing on the GitHub page understands in 30 seconds what Not-To-Do is, sees it,
can run it with sample data in one minute, and trusts that the code is maintained.

## 1. Audit: what was missing

| # | Gap (as of v0.2) | Why it matters |
|---|---|---|
| G1 | README has no screenshots, no "why", no use-case ideas | the GitHub page is text only; visitors can't see the app |
| G2 | No `LICENSE` | GitHub shows "no license"; nobody may legally reuse the code |
| G3 | No CI | no green check on PRs, no proof the tests pass |
| G4 | No linter/formatter config | inconsistent style, avoidable bugs |
| G5 | Sample data only via `seed-demo`; no importable file, no export/backup | users can't load their own list or back it up |
| G6 | No guide to *how* to use it with agents day to day | the main idea (agents run the list) is under-explained |
| G7 | No `CONTRIBUTING`, `CHANGELOG`, `SECURITY`, issue/PR templates | standard signals of a maintained project |
| G8 | `pyproject.toml` lacks license, authors, URLs, classifiers, keywords | metadata shown by PyPI/GitHub tools |
| G9 | No `.dockerignore` | local `data/`, `.venv` would be copied into the image |
| G10 | No way to link to one task or one plot | agents can't hand the human a link to "T-12" or a plot |
| G11 | GitHub repo has no description, topics or website | empty sidebar; not discoverable |

## 2. Changes

**README (G1, G6)** — hero line, badges (CI, Python, license, MCP), one hero screenshot, "Why",
feature list with a screenshot gallery (Next up, Board, Explore 2D, Explore 3D, Insights, task
drawer, dark mode), a "How it works" mermaid diagram, quick start with sample data,
"Connect your agents" (remote MCP first), "Ideas: how to use it" (short, links to
[use-cases.md](use-cases.md)), docs index, development, license.

**Screenshots (G1)** — `docs/images/*.png`, generated, not hand-made:
`scripts/screenshots.py` seeds a temporary DB with the demo data, starts the server, and drives
a headless Chromium (Playwright) through the views at 1440×900, @2x for the hero image. Re-run it
whenever the UI changes: `uv run --with playwright python scripts/screenshots.py`.

**Deep links (G10)** — the UI reads its state from the URL hash:
`#board`, `#board/12` (board with T-12 open), `#explore?x=importance&y=effort&z=urgency&color=project&size=score&scope=open`
or `#explore?view=<name>`. Opening a task updates the hash; closing restores it. Agents and
the screenshot script both use these. Documented in AGENTS.md ("link the human to `<server>/#next/12`").

**Sample data, import, export (G5)**
- `examples/sample-tasks.json`: a list of task objects (same fields as `create_task`) with
  `external_key`s `example:*`, covering every dimension, a few decided/dropped tasks.
- `nottodo import FILE [--actor]` — reads a JSON list (or `{"tasks": [...]}`); items with
  `external_key` are upserted, others created. Returns `{created, updated, failed: [...]}`;
  one bad item does not stop the rest. Works against local DB and `NOTTODO_URL`.
- `nottodo export [-o FILE] [--open-only]` — the id and all editable fields of every task
  (defaults included, so a restore resets them), in the same format, so export → import round-trips (backup, moving between
  servers). Import assigns new ids and translates `depends_on` from the exported ones.
- The loop lives in `TaskService.import_tasks` / `export_tasks`; CLI and REST
  (`POST /api/import`, `GET /api/export`) are thin adapters.

**Use cases (G6)** — `docs/use-cases.md`: concrete prompts for Claude Code / Codex / OpenClaw:
morning planning, inbox triage, calendar prep, earnings season, "should I do this?",
weekly not-to-do review, monthly hindsight review, delegation follow-ups, plotting a question.

**Project hygiene (G2–G4, G7–G9)**
- `LICENSE`: MIT.
- `.github/workflows/ci.yml`: on push/PR — `uv sync`, `ruff check`, `ruff format --check`, `pytest`
  on Python 3.11 and 3.12; Docker build smoke test.
- `ruff` in the dev group, `[tool.ruff]` config (line length 120, sensible rule set); code made clean.
- `CONTRIBUTING.md` (setup, architecture rule "behaviour lives in service.py", tests, screenshots),
  `CHANGELOG.md` (0.1 Streamlit prototype → 0.2 agent platform → 0.3 polish),
  `SECURITY.md` (token, deployment, reporting), `.github/ISSUE_TEMPLATE/{bug,feature}.md`,
  `.github/pull_request_template.md`.
- `pyproject.toml`: version 0.3.0, license, authors, URLs, keywords, classifiers.
- `.dockerignore`.

**GitHub settings (G11)** — description, topics (`mcp`, `ai-agents`, `todo`, `productivity`,
`eisenhower-matrix`, `kanban`, `fastapi`, `claude-code`), social preview image
(`docs/images/social-preview.png`, 1280×640). These are repository settings, applied by the
owner (or by the agent after the owner approves).

## 3. Done when
- `uv run pytest` and `uv run ruff check` pass locally and in CI.
- README renders on GitHub with all images; every link resolves.
- `nottodo import examples/sample-tasks.json` then `nottodo export` round-trips.
- `#board/3` and `#explore?view=…` open the right state.
