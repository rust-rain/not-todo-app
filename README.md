# Not-To-Do

A to-do list that is mostly about what **not** to do — managed by AI agents, reviewed by you.

Your agents (Claude Code, Codex, OpenClaw, …) capture tasks from conversations, email,
calendar and earnings schedules, fill in a rich set of dimensions (due date, importance,
impact, effort, cost of not doing it, who's waiting, project, goals, …), **decide**
do / schedule / delegate / **drop**, and select what you should do next. You look at the
board and make the final call.

- Requirements: [docs/user-requirements.md](docs/user-requirements.md)
- Design spec: [docs/spec.md](docs/spec.md)
- For agents: [AGENTS.md](AGENTS.md)

## Quick start

```bash
uv sync
uv run nottodo seed-demo     # optional: realistic demo tasks
uv run nottodo serve         # http://127.0.0.1:8765
```

Views: **Next up** (agent focus + ranked list with reasons), **Board** (Kanban, drag & drop),
**Matrix** (Eisenhower), **Upcoming** (by due date + scheduled slots), **Not-to-do** (dropped,
with why), **Explore** (plot tasks on any 2 or 3 dimensions — project × urgency, importance ×
effort, … — with colour and size; save views), **Insights** (what your history says really
matters: predictors of hindsight value, agent decisions you overrode, regretted drops).
Click any card for every dimension, the score breakdown, decision buttons, hindsight feedback
and the full change history (who/what/why).

## Agent interfaces

| | |
|---|---|
| MCP (remote, any machine) | `<server>/mcp` — `claude mcp add --transport http nottodo http://127.0.0.1:8765/mcp` (add `--header "Authorization: Bearer <token>"` when published) |
| MCP (stdio) | `uv run nottodo mcp` — register: `claude mcp add nottodo -- uv --directory <repo> run nottodo mcp` |
| CLI | `uv run nottodo --help` (JSON in/out) |
| REST | `/api/*`, OpenAPI docs at `/docs` |
| Calendar | subscribe to `/calendar.ics` (due dates + scheduled slots) |

Set `NOTTODO_URL` (+ `NOTTODO_TOKEN`) and the CLI and MCP server talk to a deployed server
instead of the local SQLite file — so all agents on all machines share one list.

## Deploy

```bash
docker build -t nottodo .
docker run -p 8765:8765 -v nottodo-data:/data -e NOTTODO_API_TOKEN=<long-random> nottodo
```

With `NOTTODO_API_TOKEN` set, all API calls need `Authorization: Bearer <token>`; the web UI
asks for it once; the calendar feed takes `?token=<token>`.

## Develop

```bash
uv run pytest
```
