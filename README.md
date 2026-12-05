<div align="center">

# Not-~~To~~-Do

**A to-do list your AI agents run, so you can decide what *not* to do.**

Agents (Claude Code, Codex, OpenClaw, any MCP client) capture tasks from your email, calendar and
conversations, rate them on a dozen dimensions, and decide: **do**, **schedule**, **delegate** or **drop**.
You look at the board, make the final call, and over time the agents learn what really matters to you.

[![CI](https://github.com/rust-rain/not-todo-app/actions/workflows/ci.yml/badge.svg)](https://github.com/rust-rain/not-todo-app/actions/workflows/ci.yml)
![Python 3.11+](https://img.shields.io/badge/python-3.11%2B-3776ab)
![MCP](https://img.shields.io/badge/MCP-remote%20%2B%20stdio-b4432f)
[![License: MIT](https://img.shields.io/badge/license-MIT-2f7a4b)](LICENSE)

[Quick start](#quick-start) · [Connect your agents](#connect-your-agents) · [Ideas](docs/use-cases.md) ·
[Agent guide](AGENTS.md) · [Spec](docs/spec.md)

<img src="docs/images/next-up.png" alt="Next up: the agent-selected focus list with reasons, scores and recent agent activity" width="100%">

</div>

## Why

Most to-do lists grow until they're useless. Deciding what to drop is the hard part, and it's
tedious bookkeeping: due dates, who's waiting, what it's for, what it costs to skip it.
That's exactly the work agents are good at. Not-To-Do gives them one shared store and clear rules,
and gives you a board to review their judgement:

- **Agents capture and enrich.** Every task carries due date, importance, urgency, impact, effort,
  cost of inaction, who's waiting, who asked, project, life area, goals, context, energy, source…
- **Agents judge, transparently.** A 0–100 score with a per-factor breakdown, an Eisenhower quadrant,
  and an explicit decision with a written rationale. Every change records who made it and why.
- **You decide.** Drag cards, override decisions, bring dropped tasks back. Your overrides are data.
- **The system learns.** Rate finished tasks in hindsight; Insights shows which dimensions actually
  predict value *for you*, and agents read it before judging new tasks.

## Features

<table>
<tr>
<td width="50%"><img src="docs/images/board.png" alt="Kanban board"><br><b>Board.</b> Kanban from Inbox to Done; drag to move, drop on “Dropped” to not-do it.</td>
<td width="50%"><img src="docs/images/task-drawer.png" alt="Task drawer"><br><b>Every dimension, explained.</b> Why it scores what it scores, the decision and its reason, full history.</td>
</tr>
<tr>
<td><img src="docs/images/explore-2d.png" alt="Explore in 2D"><br><b>Explore any dimensions.</b> Project × urgency, importance × effort, people waiting… with colour and size.</td>
<td><img src="docs/images/explore-3d.png" alt="Explore in 3D"><br><b>…in 3D.</b> Rotate importance × urgency × effort to find the important, urgent, cheap tasks.</td>
</tr>
<tr>
<td><img src="docs/images/insights.png" alt="Insights"><br><b>Insights.</b> What you finish vs drop, what predicts real value, which agent calls you overrode.</td>
<td><img src="docs/images/not-to-do.png" alt="Not-to-do list"><br><b>The not-to-do list.</b> Every consciously dropped task and why. Time you got back.</td>
</tr>
<tr>
<td><img src="docs/images/matrix.png" alt="Eisenhower matrix"><br><b>Matrix.</b> Eisenhower quadrants with the suggested decision for each.</td>
<td><img src="docs/images/board-dark.png" alt="Dark mode"><br><b>Upcoming, calendar feed, dark mode</b>, filters, quick capture, shareable links.</td>
</tr>
</table>

## Quick start

Requires [uv](https://docs.astral.sh/uv/) (or Python ≥ 3.11 and pip).

```bash
git clone https://github.com/rust-rain/not-todo-app && cd not-todo-app
uv sync
uv run nottodo seed-demo     # a realistic demo board (dates relative to today)
uv run nottodo serve         # → http://127.0.0.1:8765
```

Or load the [sample tasks](examples/) instead of the demo: `uv run nottodo import examples/sample-tasks.json -a me`.

With Docker:

```bash
docker build -t nottodo .
docker run -p 8765:8765 -v nottodo-data:/data -e NOTTODO_API_TOKEN=<long-random> nottodo
```

## Connect your agents

One server gives every agent the same list: the web UI, REST and **MCP at `/mcp`**.

```bash
# Claude Code
claude mcp add --transport http nottodo http://127.0.0.1:8765/mcp
# deployed, with a token
claude mcp add --transport http nottodo https://<your-server>/mcp --header "Authorization: Bearer <token>"
```

```toml
# Codex: ~/.codex/config.toml
[mcp_servers.nottodo]
url = "https://<your-server>/mcp"
bearer_token_env_var = "NOTTODO_TOKEN"
```

| Interface | For | Entry point |
|---|---|---|
| MCP, remote | any agent, any machine | `<server>/mcp` (Streamable HTTP) |
| MCP, stdio | an agent on the same machine | `uv run nottodo mcp` |
| CLI | agents with a shell, scripts | `uv run nottodo --help` (JSON in, JSON out) |
| REST | anything with HTTP | `/api/*`, OpenAPI docs at `/docs` |
| Calendar | Google / Apple / Outlook calendar | subscribe to `<server>/calendar.ics` |

Set `NOTTODO_URL` (and `NOTTODO_TOKEN`) and the CLI and stdio MCP talk to a deployed server instead of
the local SQLite file. [AGENTS.md](AGENTS.md) is the onboarding guide agents read: the workflow
(capture → enrich → judge → select → learn), naming rules, idempotent imports and recipes.

## Ideas: how to use it

Say this to your agent:

> *Plan my day with nottodo: decide every undecided task, drop what isn't worth it, and set a focus of
> at most 4 tasks. Give me the list with keys and one line of why each.*

> *Go through my unread email. Everything that needs something from me becomes a nottodo task.*

> *Show me what I finished this month and ask me how much each one really mattered. Then tell me what
> you learned about my priorities.*

More in **[docs/use-cases.md](docs/use-cases.md)**: inbox triage, calendar prep, earnings season,
"should I even do this?", weekly not-to-do review, delegation follow-ups, plots as answers.

## How it works

```mermaid
flowchart LR
    subgraph Sources
        M[Email]
        C[Calendar]
        E[Earnings dates]
    end
    subgraph Agents
        CC[Claude Code]
        CX[Codex]
        OC[OpenClaw / any MCP client]
    end
    Sources -. read by .-> Agents
    Agents -- "MCP /mcp · CLI · REST" --> S[TaskService<br/>validation · history · scoring · insights]
    You((You)) -- "web UI" --> S
    S --- DB[(SQLite)]
    S -- "calendar.ics" --> Cal[Your calendar]
```

All behaviour lives in one core, `TaskService`; MCP, CLI, REST and the UI are thin adapters, so every
interface behaves the same. Details: [design spec](docs/spec.md) · [requirements](docs/user-requirements.md).

**Score (0–100)**: importance 22 · urgency (incl. due date) 22 · impact 16 · cost of inaction 16 ·
quick win 8 · people waiting 8 · hard deadline this week 8. Insights suggests weights from your own
hindsight ratings, but never applies them on its own.

## Configuration

| Variable | Default | Meaning |
|---|---|---|
| `NOTTODO_DB` | `./data/nottodo.db` | SQLite file (local mode) |
| `NOTTODO_API_TOKEN` | — | server: require `Authorization: Bearer <token>` on `/api` and `/mcp` |
| `NOTTODO_ALLOWED_HOSTS` | — | server: extra hostnames for `/mcp` when running without a token |
| `NOTTODO_URL` / `NOTTODO_TOKEN` | — | CLI and stdio MCP: use a deployed server instead of the local file |
| `NOTTODO_ACTOR` | — | CLI: default actor name, e.g. `codex@laptop` |

Backups: `uv run nottodo export -o backup.json`; restore with `nottodo import backup.json`.
Security notes for deploying: [SECURITY.md](SECURITY.md).

## Development

```bash
uv sync
uv run pytest
uv run ruff check && uv run ruff format --check
uv run nottodo serve --reload
```

See [CONTRIBUTING.md](CONTRIBUTING.md) for the architecture rule, where changes go, and how to
regenerate the screenshots. Changes are listed in the [CHANGELOG](CHANGELOG.md).

## License

[MIT](LICENSE)
