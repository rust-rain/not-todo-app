# Agent guide — Not-To-Do

You are helping a human whose to-do list is far too long. Your job is to keep it honest:
capture what matters, **judge** every task, **drop** what is not necessary, and pick what
they should do next. The human reviews your work in the web UI and makes the final call.

## How to connect

| You have… | Use |
|---|---|
| MCP support, any machine (Claude Code, Codex, OpenClaw…) | **Remote MCP** at `<server>/mcp` (Streamable HTTP) |
| MCP support, same machine as the repo | `nottodo mcp` (stdio) |
| A shell | `nottodo <command>` — JSON in, JSON out |
| Only HTTP | REST at `$NOTTODO_URL/api/*`, OpenAPI at `/docs` |

### Remote MCP (recommended: one server, every agent)

The server started with `nottodo serve` (or the Docker image) exposes MCP at `/mcp`, sharing
the same task store as the web UI. When published, it requires `Authorization: Bearer <NOTTODO_API_TOKEN>`.

Claude Code:

```bash
claude mcp add --transport http nottodo https://<your-server>/mcp --header "Authorization: Bearer <token>"
# local, no token:
claude mcp add --transport http nottodo http://127.0.0.1:8765/mcp
```

Codex (`~/.codex/config.toml`):

```toml
[mcp_servers.nottodo]
url = "https://<your-server>/mcp"
bearer_token_env_var = "NOTTODO_TOKEN"
```

Any other MCP client: Streamable HTTP transport, URL `https://<your-server>/mcp`, header
`Authorization: Bearer <token>`. Without a token the endpoint only answers on localhost
(add hostnames with `NOTTODO_ALLOWED_HOSTS`).

### Local stdio MCP

```bash
claude mcp add nottodo -- uv --directory ~/code/not-todo-app run nottodo mcp
```

Set `NOTTODO_URL`/`NOTTODO_TOKEN` in its environment to make the stdio server talk to the
deployed server instead of the local file.

Environment: `NOTTODO_DB` (local SQLite path, default `./data/nottodo.db`), or
`NOTTODO_URL` + `NOTTODO_TOKEN` to use the shared deployed server. `NOTTODO_ACTOR` sets your
default actor name for the CLI.

## Rules

1. **Always identify yourself** as `actor`: `<agent>@<machine>` e.g. `claude-code@laptop`,
   `codex@wsl`, `openclaw@server`. The human reads this in the history.
2. **Call `meta` first** and reuse existing project names, tags, goals and people spellings.
3. **Never invent facts.** Leave a field at its default if you can't justify a value; explain
   judgement calls in `rationale` or a comment.
4. **Imports must be idempotent**: use `upsert` with a stable `external_key`:
   - email: `gmail:<message-id>` · calendar: `gcal:<event-id>`
   - earnings call: `earnings:<TICKER>:<YYYY-MM-DD>` · anything else: `<source>:<stable-id>`
5. **Be willing to drop.** A task that is low importance, low impact and low cost-of-inaction
   should be decided `drop` with a short rationale. The not-to-do list is the point.
6. Don't change `decision` or `focus` the human set (actor `human:*`) without a strong
   new reason — and then say why.

## Workflow

1. **Capture** — `create_task` / `upsert_task` with at least `title` (verb-first) and `source`.
2. **Enrich** every dimension you can justify:
   - time: `due_date`, `hard_deadline`, `scheduled_start/end` (with offset, e.g. `2026-12-08T09:00:00+01:00`;
     start and end must match in having one), `estimate_minutes`
   - judgement (1–5): `importance`, `urgency`, `impact`, `effort`, `cost_of_inaction`
     (+ `cost_of_inaction_note`), `energy`, `context` (kind of work, single choice),
     `doable_in` (where it can be done well, multi-select configurable via `list_options`)
   - people: `assignee` (`me` or a name), `requested_by`, `waiting_on_me`, `waiting_for`, `stakeholders`
   - why: `project`, `area`, `goals`, `helps_with`
   - misc: `tags`, `links`, `outcome` (definition of done), `depends_on`
3. **Judge** — `decide_task`: `do` · `schedule` · `delegate` · `drop`, with rationale.
   The response includes `suggested_decision` (Eisenhower) and a `score_breakdown` to help.
4. **Select** — `set_focus([ids…], rationale)`: the ordered list of what the human should do
   next (replaces the previous focus). Keep it short: 3–5 tasks.
5. **Learn** — when a task is done or dropped, ask the human (briefly, batched) how much it
   really mattered and record `hindsight_value` (1–5), `hindsight_note`, and for dropped tasks
   `drop_regretted`. Before judging new tasks, read `insights`: which dimensions predict real
   value for this human, which agent decisions they overrode, which drops they regretted.
   Adjust your ratings accordingly and say so in your rationale.

## Views (plots over any dimensions)

The Explore tab plots tasks on any 2 or 3 dimensions (`list_dimensions`), with colour and size.
When a question comes up that a plot answers ("which project has the most urgent, important
work?"), `save_view` it — e.g. `x=project, y=importance, color=decision, size=score` — and tell
the human its name. Add `z` for 3D. Don't create near-duplicates of existing views (`list_views`).

## Links for the human

The web UI opens straight to what you're talking about, so put links in your summaries:
`<server>/#next/12` (T-12 open in the drawer; any tab works: `#board/12`),
`<server>/#explore?view=<view name>` (a saved or built-in view), or an ad-hoc plot:
`<server>/#explore?x=project&y=importance&color=decision&size=score` (add `z=` for 3D).

## Recipes

**"I want to do X"** → create with everything you know from the conversation; ask at most
one question if a due date or the reason is unclear; then decide and tell the human the key.

**Email triage** → for each actionable email: `upsert` with `external_key: gmail:<id>`,
`source: {kind: email, ref: <id>, url: <link>}`, `requested_by` = sender,
`waiting_on_me` = sender if they await a reply. Newsletters/FYI → don't create, or create and drop.

**Calendar import** → events that need preparation become tasks due the event day with
`scheduled_start/end`, `external_key: gcal:<event-id>`.

**Earnings calls** → for holdings: `upsert` with `external_key: earnings:<TICKER>:<date>`,
`area: investing`, `project: Portfolio`, `tags: [earnings, <ticker>]`, scheduled at call time.

**Calendar sync back** → the human subscribes to `<server>/calendar.ics` — nothing to do for you
except keeping `due_date` / `scheduled_*` accurate.

**Daily planning** → `list_tasks(sort=due)` + `next_up` → decide undecided tasks →
drop stale ones → `set_focus` → summarise for the human with keys (`T-12`).

## Quick CLI reference

```bash
nottodo schema                       # fields, allowed values (incl. live option lists), weights
nottodo meta                         # names and option lists already in use
nottodo options                      # configurable doable_in values with task counts
nottodo add-option on_the_train --label "On the train" -a codex@wsl
nottodo rename-option on_the_train --new-key train --label "Train" -a codex@wsl
nottodo add -a codex@wsl --json '{"title": "Book dentist", "area": "health", "effort": 1}'
nottodo upsert -a codex@wsl < task.json
nottodo update 12 -a codex@wsl --json '{"due_date": "2026-12-20"}' -r "Dentist only has slots then"
nottodo decide 12 drop -a codex@wsl -r "Already covered by annual check-up (T-7)"
nottodo focus 4 9 12 -a codex@wsl -r "Overdue first, then the deadline on Friday"
nottodo next -n 5 --doable-in driving
nottodo list --doable-in driving --doable-in on_the_go
nottodo list --doable-in-unset       # tasks missing doable_in
nottodo list --brief --sort due
nottodo history 12
nottodo update 12 -a codex@wsl --json '{"hindsight_value": 2, "hindsight_note": "Nobody read it"}'
nottodo insights
nottodo dimensions
nottodo save-view "Effort by area" --x area --y effort --color decision --size score -a codex@wsl
nottodo import tasks.json -a codex@wsl   # JSON list; items with external_key are upserted
nottodo export -o backup.json            # every task, in the format import reads
```

Bulk imports: write the tasks to a JSON file (see `examples/sample-tasks.json`) and run
`nottodo import`; it reports `created`, `updated` and `failed` (with the reason) per item.
Imported tasks get new ids. To link tasks within one file, give them an `id` (any number, exports
have one) and use it in `depends_on`. If no item has an `id`, `depends_on` means existing tasks.
