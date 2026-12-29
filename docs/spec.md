# Spec — Agent-Managed Not-To-Do App (v0.3)

Implements [user-requirements.md](user-requirements.md). Requirement IDs (R#) are referenced inline.

## 1. Architecture

```
            ┌──────────── agents ────────────┐         ┌── you ──┐
            │ shell (CLI)   MCP clients  HTTP │         │ browser │
            └─────┬────────────┬──────────┬───┘         └────┬────┘
                  │            │          │                  │
          nottodo CLI     nottodo mcp     │                  │
                  │            │          ▼                  ▼
                  └──► Backend ◄──── FastAPI server (REST + web UI + ICS)
                       │    │
             LocalBackend  HttpBackend  (chosen by NOTTODO_URL)
                       │
                  TaskService ── scoring ── SQLite (tasks, events)
```

* **One core** (`nottodo.service.TaskService`) owns validation, history, scoring and ranking.
  Every interface is a thin adapter over it, so behaviour is identical everywhere (R1, R2).
* **Three agent interfaces** (R1–R3):
  1. **CLI** `nottodo …` — JSON in/out, works for any agent with a shell.
  2. **MCP server** `nottodo mcp` (stdio) — native tools for Claude / Codex / OpenClaw.
  3. **REST API** `/api/*` with OpenAPI at `/docs` — for remote agents once published.
* CLI and MCP talk to a local SQLite file by default, or to a deployed server when
  `NOTTODO_URL` is set (`HttpBackend`). So agents on other machines share one store (R2, R22).
* **Web UI** (static HTML/JS served by the same FastAPI app) for review (R14–R19).
* **Storage**: SQLite (`NOTTODO_DB`, default `./data/nottodo.db`). Tasks are stored as
  validated JSON documents (schema evolves freely as dimensions are added) plus an
  append-only `events` table. Personal scale (≤ tens of thousands of tasks) makes in-process
  filtering fine. The server's threads share one connection behind a lock, so reads never see
  uncommitted changes; other processes are isolated by WAL mode. Read-then-write operations such as
  `upsert` run in one `BEGIN IMMEDIATE` transaction.
* The Streamlit prototype is replaced; its Eisenhower plot lives on as the Matrix view (R16).

## 2. Data model (R7–R9)

`Task` (Pydantic, `extra="forbid"` so typos by agents are rejected, R9):

| Group | Field | Type | Notes |
|---|---|---|---|
| Identity | `id` | int | shown as `T-12` |
| | `external_key` | str? unique | idempotency key, e.g. `gmail:<msg-id>`, `earnings:NVDA:2027-02-25` (R5) |
| What | `title` | str (≤200) | required, verb-first |
| | `description` | str | |
| | `outcome` | str | definition of done |
| Workflow | `status` | `inbox · backlog · next · in_progress · waiting · done · dropped` | Kanban columns (R14) |
| | `decision` | `undecided · do · schedule · delegate · drop` | explicit call (R10) |
| | `decision_rationale` | str | required when decision ≠ undecided |
| | `focus_rank` | int? | set only via *focus* (R11) |
| Time | `due_date` | date? | (R8) |
| | `hard_deadline` | bool | missing it has real consequences |
| | `scheduled_start` / `scheduled_end` | datetime? | calendar slot (R17, R20) |
| | `estimate_minutes` | int? | |
| Judgement (1–5) | `importance`, `urgency`, `impact`, `effort`, `cost_of_inaction` | int | `urgency` is also derived from `due_date`; the higher wins |
| | `energy` | `low · medium · high` | |
| | `context` | `deep_work · shallow_work · admin · communication · errand · meeting · learning · creative` | kind of work (single choice, unchanged) |
| | `doable_in` | `[str]` | settings where the task can be done well (multi-select, configurable via `option_lists`, e.g. `quiet_focus`, `driving`) |
| People | `assignee` | str | `me` by default; anyone else ⇒ delegated |
| | `requested_by` | str? | |
| | `waiting_on_me` | [str] | people blocked by me |
| | `waiting_for` | [str] | people I am blocked by |
| | `stakeholders` | [str] | |
| Why | `project` | str? | |
| | `area` | `work · career · finance · investing · health · family · relationships · home · learning · admin · personal · fun` | life area |
| | `goals` | [str] | goals this serves |
| | `helps_with` | str | what it does for me |
| | `cost_of_inaction_note` | str | what happens if I never do it |
| Misc | `tags` | [str] | free, lowercase-kebab normalised |
| | `links` | [{label,url}] | |
| | `source` | {kind, ref, url} | kind ∈ `manual · agent · email · calendar · earnings · chat · meeting · other` |
| | `depends_on` | [int] | task ids |
| Audit | `created_by`, `updated_by`, `created_at`, `updated_at`, `completed_at` | | (R4) |

Every write requires an **actor** (`claude-code@laptop`, `codex`, `human:web`, …) and
may carry a **rationale**. Each write appends an `Event {task_id, at, actor, action,
changes{field:[old,new]}, rationale}`; comments are events with action `comment` (R4, R18).

## 3. Decision engine (R10–R13)

**Effective urgency** = max(agent urgency, due-date urgency) where due-date urgency is
5 (overdue / ≤1 day), 4 (≤3 d), 3 (≤7 d), 2 (≤30 d), else 1.

**Score (0–100)** — a weighted, explained sum:

| factor | weight |
|---|---|
| importance | 22 |
| effective urgency | 22 |
| impact | 16 |
| cost of inaction | 16 |
| low effort (quick win) | 8 |
| people waiting on me (capped 3) | 8 |
| hard deadline within 7 days | 8 |

Each 1–5 rating is normalised to 0–1 before weighting. The API returns a `score_breakdown`
list (`factor, points, why`) so the UI can answer "why is this on top?" (R12).

**Eisenhower quadrant**: important = importance ≥ 4 or impact ≥ 4; urgent = effective urgency ≥ 4.
**Suggested decision**: Q1 → do, Q2 → schedule, Q3 → delegate, Q4 → drop. The explicit
`decision` always wins; the suggestion helps agents and is shown as a hint.

**Next up** (R11, R15): open tasks (not done/dropped, not `waiting`, assignee `me`,
dependencies done, decision ≠ drop/delegate) ordered by `focus_rank` first (agent's
explicit selection), then by score. `set_focus(ids, rationale)` replaces the whole focus
list atomically and moves those tasks to `next`.

**Drop** (`decide … drop`, or moving a card to Dropped) sets status `dropped` and replaces the rationale of
any earlier decision; the Not-to-do view lists them with rationale (R13).

## 4. Interfaces

### CLI (`nottodo`, JSON output)
`schema` · `guide` · `list [--status --project --area --assignee --tag --doable-in --doable-in-unset --q --include-closed]` ·
`get ID` · `add --json '{…}'` (or stdin) · `update ID --json '{…}' [--rationale]` ·
`upsert --json '{…}'` (requires `external_key`) · `decide ID do|schedule|delegate|drop --rationale` ·
`move ID STATUS` · `comment ID TEXT` · `history ID` · `next [--limit --doable-in --doable-in-unset]` ·
`focus ID… --rationale` · `meta` · `options` · `add-option` · `rename-option` · `delete-option` ·
`serve` · `mcp` · `seed-demo` · `ics` ·
`import FILE` (JSON list; `external_key` items upserted) · `export [-o FILE] [--open-only]`.
Exported tasks carry their `id`; import assigns new ids and translates `depends_on` accordingly.
Global: `--actor` (or `NOTTODO_ACTOR`), `NOTTODO_URL`, `NOTTODO_TOKEN`, `NOTTODO_DB`.

### MCP tools
`get_schema`, `list_tasks`, `get_task`, `create_task`, `update_task`, `upsert_task`,
`decide_task`, `move_task`, `comment_task`, `task_history`, `next_up`, `set_focus`, `meta`,
`list_dimensions`, `list_views`, `save_view`, `delete_view`, `list_options`, `add_option`,
`rename_option`, `delete_option`, `insights` — writes take an
`actor` argument; descriptions explain the workflow (R3). Served over stdio (`nottodo mcp`)
and over Streamable HTTP at `/mcp` (§6).
REST additionally: `GET /api/dimensions`, `GET/PUT/DELETE /api/views`, `GET /api/insights`.

### REST
`GET/POST /api/tasks`, `GET/PATCH /api/tasks/{id}`, `POST /api/tasks/upsert`,
`POST /api/tasks/{id}/decision`, `POST /api/tasks/{id}/comments`, `GET /api/tasks/{id}/events`,
`GET /api/next`, `PUT /api/focus`, `GET /api/schema`, `GET /api/meta`,
`GET/POST /api/options/{dimension}`, `PATCH/DELETE /api/options/{dimension}/{key}`,
`POST /api/import`,
`GET /api/export`, `GET /calendar.ics`.
Actor via `X-Actor` header (required on writes). If `NOTTODO_API_TOKEN` is set, all `/api`
routes require `Authorization: Bearer <token>`; the ICS feed accepts `?token=` (R22).

### Calendar sync (R20, R21)
`/calendar.ics` (and `nottodo ics`) emits an iCalendar feed: all-day events on due dates,
timed events for scheduled slots. Subscribe to it from Google Calendar → one-way sync with
no OAuth. Slots with a timezone offset are emitted in UTC, slots without one as floating local time;
start and end must agree on having one. With `NOTTODO_API_TOKEN` set, the subscription link carries
the token (`?token=`); the Upcoming tab copies it.

Agents with Gmail / Calendar connectors read those sources and call `upsert` with stable
`external_key`s, so reruns update instead of duplicating (R5, R21).

### Agent onboarding (R3, R6)
`AGENTS.md` (read automatically by Codex; `CLAUDE.md` points to it) explains the
workflow: *capture → enrich all dimensions → judge (decide) → select focus*, conventions
for actors and external keys, and recipes (email triage, calendar import, earnings calls,
"I want to do X"). `nottodo guide` prints the same.

## 5. Web UI (R14–R19)
Single page, no build step: header with filters (search, project, area, assignee, tag) and
tabs — **Next up** (ranked cards with score breakdown + agent focus marker), **Board**
(Kanban, drag cards between columns ⇒ PATCH as `human:web`), **Matrix** (Eisenhower 2×2),
**Upcoming** (overdue / this week / later, plus scheduled slots), **Not-to-do**.
Clicking a card opens a drawer with every dimension, decision buttons, comments and history.
A quick-capture box adds to Inbox. Token prompt if the server requires one.
The URL hash is a deep link: `#<tab>`, `#<tab>/<task id>` (drawer open), and
`#explore?view=<name>` or `#explore?x=…&y=…&z=…&color=…&size=…&scope=…`, so agents can link the
human straight to a task or a plot ([repo-polish-spec.md](repo-polish-spec.md)).

## 6. Remote MCP (R24)
The FastAPI server also serves the MCP tools over **Streamable HTTP at `/mcp`** (stateless
mode), backed by the same `TaskService` in-process. So one deployed server gives every agent:
web UI, REST and MCP. If `NOTTODO_API_TOKEN` is set, `/mcp` requires
`Authorization: Bearer <token>` (and DNS-rebinding protection is relaxed because the token
already protects it); without a token only localhost hosts are accepted.
`NOTTODO_ALLOWED_HOSTS` (comma-separated) adds extra allowed `Host` headers.
`nottodo mcp` (stdio) stays for agents that prefer a local process.

## 7. Explore: any dimensions, 2D/3D (R25–R27)
`TaskService.DIMENSIONS` is the catalogue of plottable dimensions, each `numeric` or
`categorical` (ratings, score, effective urgency, days until due, estimate, people waiting, age,
hindsight value; project, area, status, decision, assignee, context, energy, quadrant,
requested by, source kind, hard deadline). Task views carry every dimension as a field.

The **Explore** tab picks X, Y, optional Z (→ 3D), colour and size from that catalogue, plus a
scope (open / closed / all). Categorical axes are laid out as bands, 1–5 ratings get a small
deterministic jitter so equal tasks don't hide each other, and rating axes show the "≥ 4"
threshold lines. Clicking a point opens the task. Rendering uses Plotly, served from the
`plotly` Python package (no CDN).

**Saved views** (`views` table: name, description, config, created_by) — built-in presets plus
views saved by the human or by agents (`save_view` in MCP/CLI/REST). Config is validated against
the dimension catalogue.

## 8. Learning loop (R28)
Feedback fields on tasks: `hindsight_value` (1–5, "how much did this matter, in hindsight?"),
`hindsight_note`, and `drop_regretted` (for dropped tasks). The drawer asks for them on closed
tasks; agents may ask the human and record them.

`TaskService.insights()` computes from history:
- outcomes: done / dropped / open, drop rate, median days to done, done late;
- done vs dropped: mean of each rating for each group (what do I actually finish?);
- **predictors**: correlation of each numeric dimension with `hindsight_value` (n shown),
  and data-suggested score weights next to the current ones (shown, never auto-applied);
- by area and project: done / dropped / open and mean hindsight value;
- human overrides: decisions a human changed after an agent decided (agents learn from these);
- regretted drops.
Shown in the **Insights** tab and via `insights` in CLI/MCP/REST, so agents can calibrate
their judgement. Changing the score weights from this data is a later, explicit step.

## 9. Delivery
* `uv`-managed Python ≥3.11 package; deps: fastapi, uvicorn, pydantic, typer, httpx, mcp, plotly.
* `pytest` suite for model validation, scoring, service, REST, CLI and the HTTP backend; `ruff`;
  GitHub Actions CI (lint, tests on 3.11–3.13, CLI smoke test, Docker build). MIT license.
* `Dockerfile` for deployment (SQLite on a mounted volume). Deployment itself is a
  follow-up decision for the owner (host, domain, token).
* `nottodo seed-demo` fills a realistic demo board for review.
