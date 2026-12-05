# Spec — Agent-Managed Not-To-Do App (v0.2)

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
  filtering fine.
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
| | `context` | `deep_work · shallow_work · admin · communication · errand · meeting · learning · creative` | |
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

**Drop** (`decide … drop`) sets status `dropped`; the Not-to-do view lists them with rationale (R13).

## 4. Interfaces

### CLI (`nottodo`, JSON output)
`schema` · `guide` · `list [--status --project --area --assignee --tag --q --include-closed]` ·
`get ID` · `add --json '{…}'` (or stdin) · `update ID --json '{…}' [--rationale]` ·
`upsert --json '{…}'` (requires `external_key`) · `decide ID do|schedule|delegate|drop --rationale` ·
`move ID STATUS` · `comment ID TEXT` · `history ID` · `next [--limit]` ·
`focus ID… --rationale` · `meta` · `serve` · `mcp` · `seed-demo` · `ics`.
Global: `--actor` (or `NOTTODO_ACTOR`), `NOTTODO_URL`, `NOTTODO_TOKEN`, `NOTTODO_DB`.

### MCP tools
`get_schema`, `list_tasks`, `get_task`, `create_task`, `update_task`, `upsert_task`,
`decide_task`, `comment_task`, `task_history`, `next_up`, `set_focus`, `meta` — each with
an `actor` argument and descriptions that explain the workflow (R3).

### REST
`GET/POST /api/tasks`, `GET/PATCH /api/tasks/{id}`, `POST /api/tasks/upsert`,
`POST /api/tasks/{id}/decision`, `POST /api/tasks/{id}/comments`, `GET /api/tasks/{id}/events`,
`GET /api/next`, `PUT /api/focus`, `GET /api/schema`, `GET /api/meta`, `GET /calendar.ics`.
Actor via `X-Actor` header (required on writes). If `NOTTODO_API_TOKEN` is set, all `/api`
routes require `Authorization: Bearer <token>`; the ICS feed accepts `?token=` (R22).

### Calendar sync (R20, R21)
`/calendar.ics` (and `nottodo ics`) emits an iCalendar feed: all-day events on due dates,
timed events for scheduled slots. Subscribe to it from Google Calendar → one-way sync with
no OAuth. Agents with Gmail / Calendar connectors read those sources and call `upsert` with
stable `external_key`s, so reruns update instead of duplicating (R5, R21).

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

## 6. Delivery
* `uv`-managed Python ≥3.11 package; deps: fastapi, uvicorn, pydantic, typer, httpx, mcp.
* `pytest` suite for model validation, scoring, service, REST, CLI and the HTTP backend.
* `Dockerfile` for deployment (SQLite on a mounted volume). Deployment itself is a
  follow-up decision for the owner (host, domain, token).
* `nottodo seed-demo` fills a realistic demo board for review.
