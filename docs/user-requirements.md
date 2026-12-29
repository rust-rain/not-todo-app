# User Requirements — Not-To-Do App

Captured 2026-12-05 from the product owner (Rustam). Each requirement has an ID so the
spec, code and tests can refer to it.

## Problem

My to-do list is huge, and most of what is on it is not actually necessary. I want a
tool that helps me **decide quickly** what to do, what to delegate, what to schedule and —
most importantly — what **not** to do.

## Core idea

The app is **built by agents, for agents**. My AI agents (Claude, Codex, OpenClaw, …)
manage the list: they create tasks, fill in every detail, judge them, and pick what I do
next. I mostly *look* at the result and make the final call.

Because agents do the data entry, the data model can be **very detailed** — many
dimensions, tags and parameters per task — without burdening me.

## Requirements

### Agents as first-class users
- **R1** Any of my agents can create, update, judge and close tasks without a human in the loop.
- **R2** Agents in different environments (local shell, WSL, cloud, other machines) can all
  reach the same task store — locally via CLI and, once published, over the network.
- **R3** The interface is self-describing: an agent that has never seen the app can discover
  the fields, allowed values and workflow on its own.
- **R4** Every change records *which* agent made it and why, so I can review and trust it.
- **R5** Agents can import tasks from external sources (email, calendar, earnings-call
  schedules, …) without creating duplicates when they run again.
- **R6** I can tell any agent "I want to do X" and it creates a properly filled-in task.

### Rich, multi-dimensional tasks
- **R7** Tasks carry many judging dimensions, not just importance/urgency. At minimum:
  assignee, who is waiting on it, who requested it, project, life area, which goal it serves
  / what it helps me with, impact, effort, cost of not doing it, energy needed, context,
  tags, source and links.
- **R8** Tasks have due dates (and optionally scheduled time slots and estimates).
- **R9** Validation is strict enough that agent-written data stays consistent
  (enumerated values where it matters, free tags where it does not).

### Deciding what (not) to do
- **R10** Every task can get an explicit decision: do, schedule, delegate, or **drop**
  (not-to-do), with a written rationale.
- **R11** Agents can select which tasks I should do next, in order, with reasons.
- **R12** Absent an explicit agent selection, the app ranks tasks by a transparent score
  that I can understand ("why is this on top?").
- **R13** The not-to-do list is a first-class view: what was dropped and why.

### Views for me
- **R14** Kanban board by status.
- **R15** "Next up" view showing what to do now.
- **R16** Eisenhower matrix (heritage of the original prototype).
- **R17** Upcoming / calendar view by due date and scheduled time.
- **R18** Task detail with all dimensions and the change history.
- **R19** Filters: project, area, assignee, tag, free-text search.

### Integrations
- **R20** Tasks sync to my calendar (due dates and scheduled slots visible in my calendar).
- **R21** Agents can feed tasks in from my email and calendar, and add things like earnings
  calls (via R5).

### Delivery
- **R22** The app can be published (deployed) so all agents and I can access it; writes are
  protected by a token when it is exposed.
- **R23** Everything is delivered as one pull request I can review, plus a running app I can
  look at.

### Added 2026-12-05 (review feedback on the first version)

- **R24** One MCP server that **all** my agents can connect to — on any machine, not only
  agents running next to the repo. It must be reachable over the network once the app is
  published, protected by the same token.
- **R25** Visualise tasks on **any** pair of tracked dimensions, not just importance × urgency:
  e.g. project × urgency, importance × effort, impact × effort, … Categorical dimensions
  (project, area, assignee, …) work as axes too.
- **R26** Optionally in **3D** (three dimensions at once), plus colour and size as extra dimensions.
- **R27** Useful views can be saved and reused — by me and by agents (agents may generate views).
- **R28** The app **learns over time** which tasks really mattered and what matters most to me:
  capture hindsight feedback on finished and dropped tasks, and show which dimensions actually
  predict value, how agents' judgement compares to mine, and where my time went.

### Presentation (third request)
- **R29** The GitHub repository looks clean and professional: screenshots of the app, sample data,
  ideas for how to use it, and whatever else a well-kept project has. Gaps are collected, specified
  ([repo-polish-spec.md](repo-polish-spec.md)) and fixed in the same pull request.

### Added 2026-12-29 (EXP-141)
- **R30** Tasks carry an optional multi-value `doable_in` field ("Where can I do this?"), separate from
  the single-choice `context` (kind of work). Its allowed values live in the database (with neutral
  defaults) and can be added, renamed and deleted without code changes. Filterable with OR semantics
  and an `Unset` filter in the web UI (phone-friendly), REST API, CLI and MCP (including `next_up`).

## Out of scope for this iteration
- Multi-user accounts / sharing with other humans.
- The app itself logging into Gmail/Google Calendar (agents already have those connectors;
  the app stays a clean store + decision engine).
- Native mobile app.
