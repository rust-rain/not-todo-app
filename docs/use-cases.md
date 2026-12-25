# Ideas: how to use Not-To-Do

Not-To-Do works best when your agents do the bookkeeping and you only make calls.
Connect your agent once ([AGENTS.md](../AGENTS.md#how-to-connect)), then use prompts like these.
They work the same in Claude Code, Codex, OpenClaw or any MCP client.

## Daily

**Morning plan (2 minutes)**
> Plan my day with nottodo: decide every undecided task, drop what isn't worth it, and set a focus of
> at most 4 tasks that fit my calendar today. Give me the list with keys and one line of why each.

**"Should I even do this?"**
> Someone asked me to review the onboarding wiki. Add it to nottodo with what you know, judge it
> against my other work, and tell me honestly if it belongs on the not-to-do list.

**Capture from a conversation**
> Put the three follow-ups from this meeting into nottodo. Marco is waiting on the API decision,
> due Friday. The rest isn't urgent.

## Inbox and calendar

**Email triage** (agent with a Gmail connector)
> Go through my unread email from the last 2 days. Every email that needs something from me becomes a
> nottodo task (upsert with `gmail:<message-id>`), with sender as requested_by. Newsletters: don't create.

**Calendar prep** (agent with a Calendar connector)
> For every meeting this week that needs preparation, create a prep task due that day and scheduled
> before it (`gcal:<event-id>`). Skip meetings where I'm optional.

**See tasks in your calendar** — subscribe Google Calendar to `<server>/calendar.ics`. Due dates and
scheduled slots show up automatically.

## Investing

**Earnings season**
> Look up the next earnings dates for my holdings (NVDA, MSFT, ASML). Add one task per call with
> `earnings:<TICKER>:<date>`, scheduled at call time, area investing, project Portfolio. Drop the ones
> where I hold less than 2 % of the portfolio.

## Weekly and monthly

**Weekly not-to-do review**
> Review my nottodo backlog. Anything older than three weeks that nobody is waiting on: propose to drop
> it, with a one-line reason each. Wait for my OK before dropping.

**Delegation follow-up**
> List everything I delegated or am waiting for. Draft a short nudge for anything with no update in a week.

**Hindsight review (teaches your agents what matters to you)**
> Show me what I finished or dropped this month, one line each, and ask me to rate how much each one
> really mattered (1–5). Record my answers as hindsight_value, then read `insights` and tell me what you
> learned about my priorities.

## Looking at the big picture

**Ask a question as a plot**
> Which project has the most important work that isn't scheduled yet? Save a view for it.

The agent saves an Explore view (e.g. `x=project, y=importance, color=decision`), and you open it
in the UI or by link: `<server>/#explore?view=<name>`.

**Link to a task** — agents can hand you `<server>/#next/12` to open T-12 directly.

## Moving data

```bash
nottodo export -o backup.json          # everything, as JSON
nottodo import backup.json -a me       # restore or move to another server (NOTTODO_URL)
nottodo import examples/sample-tasks.json -a me   # try it with sample data
```
