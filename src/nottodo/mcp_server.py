"""MCP server (stdio). Gives Claude Code, Codex, OpenClaw… native tools for the not-to-do list."""

from __future__ import annotations

from typing import Any

from mcp.server.mcpserver import MCPServer

from .backend import Backend, backend_from_env
from .service import NotToDoError

INSTRUCTIONS = """\
This is the human's not-to-do list: a task store managed by agents, reviewed by the human.
Workflow: (1) CAPTURE with create_task, or upsert_task with a stable external_key when importing
from email/calendar/earnings so reruns don't duplicate; (2) ENRICH every dimension you can justify
(due_date, importance, urgency, impact, effort, cost_of_inaction, assignee, requested_by,
waiting_on_me, project, area, doable_in, goals, helps_with, tags, source); (3) JUDGE with decide_task:
do | schedule | delegate | drop, always with a rationale — be willing to drop, most tasks are
not necessary; (4) SELECT with set_focus: the ordered list of what the human should do next;
(5) LEARN: after tasks are done/dropped, ask the human how much they mattered and record
hindsight_value / drop_regretted; read `insights` to calibrate your judgement to the human's
real priorities. You can also save_view plots over any dimensions for the human to explore.
Use list_options / add_option / rename_option / delete_option to inspect or edit configurable
option lists (currently `doable_in`, where a task can be done well — distinct from `context`).
Call meta first to reuse existing project names, tags and people. Every write needs `actor`,
e.g. 'claude-code@laptop'. Call get_schema for all fields and allowed values.
"""


def build(backend: Backend | None = None) -> MCPServer:
    b = backend or backend_from_env()
    mcp = MCPServer("nottodo", instructions=INSTRUCTIONS)

    def call(fn, *args: Any, **kw: Any) -> Any:
        try:
            return fn(*args, **kw)
        except NotToDoError as e:
            return {"error": e.message, "details": e.details}

    @mcp.tool()
    def get_schema() -> dict:
        """All task fields with types/allowed values, score weights and the workflow."""
        return call(b.schema)

    @mcp.tool()
    def meta() -> dict:
        """Projects, tags, people, goals and status counts already in use. Reuse these names."""
        return call(b.meta)

    @mcp.tool()
    def list_tasks(
        status: list[str] | None = None,
        project: str | None = None,
        area: str | None = None,
        assignee: str | None = None,
        tag: str | None = None,
        q: str | None = None,
        decision: str | None = None,
        doable_in: list[str] | None = None,
        doable_in_unset: bool = False,
        include_closed: bool = False,
        sort: str = "score",
    ) -> list[dict] | dict:
        """List tasks (open by default) with score, quadrant and suggested decision.
        `doable_in` matches tasks fitting at least one setting; `doable_in_unset=True` returns only unset tasks.
        sort: score|due|id."""
        return call(
            b.list_tasks,
            status=status,
            project=project,
            area=area,
            assignee=assignee,
            tag=tag,
            q=q,
            decision=decision,
            doable_in=doable_in,
            doable_in_unset=doable_in_unset,
            include_closed=include_closed,
            sort=sort,
        )

    @mcp.tool()
    def get_task(task_id: int) -> dict:
        """One task with all dimensions and its score breakdown."""
        return call(b.get_task, task_id)

    @mcp.tool()
    def create_task(fields: dict, actor: str, rationale: str = "") -> dict:
        """Create a task. `fields` uses the names from get_schema; only `title` is required,
        but fill in every dimension you can justify. Example:
        {"title": "Reply to Anna about Q1 budget", "due_date": "2026-12-10", "importance": 4,
         "requested_by": "Anna", "waiting_on_me": ["Anna"], "project": "Budget 2027", "area": "work",
         "effort": 1, "tags": ["email"], "source": {"kind": "email", "ref": "<msg-id>"}}"""
        return call(b.create_task, fields, actor, rationale)

    @mcp.tool()
    def update_task(task_id: int, fields: dict, actor: str, rationale: str = "") -> dict:
        """Partially update a task: only the given fields change. Lists are replaced, not merged."""
        return call(b.update_task, task_id, fields, actor, rationale)

    @mcp.tool()
    def upsert_task(fields: dict, actor: str, rationale: str = "") -> dict:
        """Create or update by fields.external_key (required). Use for imports: 'gmail:<message-id>',
        'gcal:<event-id>', 'earnings:<TICKER>:<YYYY-MM-DD>'. Returns {created, task}."""
        return call(b.upsert_task, fields, actor, rationale)

    @mcp.tool()
    def decide_task(task_id: int, decision: str, rationale: str, actor: str) -> dict:
        """Make the call: do | schedule | delegate | drop | undecided. `drop` = not-to-do list.
        Rationale is required and shown to the human."""
        return call(b.decide, task_id, decision, rationale, actor)

    @mcp.tool()
    def move_task(task_id: int, status: str, actor: str, rationale: str = "") -> dict:
        """Move to a Kanban column: inbox | backlog | next | in_progress | waiting | done | dropped."""
        return call(b.move, task_id, status, actor, rationale)

    @mcp.tool()
    def comment_task(task_id: int, text: str, actor: str) -> dict:
        """Add a note to the task's history (findings, progress, questions for the human)."""
        return call(b.comment, task_id, text, actor)

    @mcp.tool()
    def task_history(task_id: int) -> list[dict] | dict:
        """Every change and comment on a task: who, when, what, why."""
        return call(b.history, task_id)

    @mcp.tool()
    def next_up(
        limit: int = 10,
        project: str | None = None,
        area: str | None = None,
        doable_in: list[str] | None = None,
        doable_in_unset: bool = False,
    ) -> list[dict] | dict:
        """What the human should do next: agent-selected focus first, then by score.
        Filter by `doable_in` (at least one matches) or `doable_in_unset=True`."""
        return call(
            b.next_up,
            limit,
            project=project,
            area=area,
            doable_in=doable_in,
            doable_in_unset=doable_in_unset,
        )

    @mcp.tool()
    def set_focus(task_ids: list[int], rationale: str, actor: str) -> list[dict] | dict:
        """Replace the focus list with these task ids in order (first = do first). Explain why."""
        return call(b.set_focus, task_ids, rationale, actor)

    @mcp.tool()
    def list_dimensions() -> dict:
        """Dimensions that can be plotted in the Explore view (numeric and categorical)."""
        return call(b.dimensions)

    @mcp.tool()
    def list_views() -> list[dict] | dict:
        """Built-in and saved Explore views (plots over any dimensions, 2D or 3D)."""
        return call(b.list_views)

    @mcp.tool()
    def save_view(
        name: str,
        x: str,
        y: str,
        actor: str,
        z: str | None = None,
        color: str | None = None,
        size: str | None = None,
        scope: str = "open",
        description: str = "",
    ) -> dict:
        """Save (or replace) an Explore view the human can open in the UI. Axes are names from
        list_dimensions; set z for a 3D plot; size must be numeric; scope: open | closed | all.
        Example: name='Deep work by project', x='project', y='impact', color='context', size='effort'."""
        config = {"x": x, "y": y, "z": z, "color": color, "size": size, "scope": scope}
        return call(b.save_view, name, config, actor, description)

    @mcp.tool()
    def delete_view(name: str, actor: str) -> dict:
        """Delete a saved (non built-in) view."""
        return call(b.delete_view, name, actor)

    @mcp.tool()
    def list_options(dimension: str = "doable_in") -> list[dict] | dict:
        """List allowed values for a configurable dimension (default: 'doable_in'), with task counts."""
        return call(b.list_options, dimension)

    @mcp.tool()
    def add_option(dimension: str, key: str, actor: str, label: str | None = None) -> dict:
        """Add an allowed value (snake_case key) to a configurable dimension (e.g. 'doable_in')."""
        return call(b.add_option, dimension, key, actor, label)

    @mcp.tool()
    def rename_option(
        dimension: str,
        old_key: str,
        actor: str,
        new_key: str | None = None,
        label: str | None = None,
    ) -> dict:
        """Rename a configurable option's key and/or label. Changing the key migrates all tasks using it."""
        return call(b.rename_option, dimension, old_key, actor, new_key, label)

    @mcp.tool()
    def delete_option(dimension: str, key: str, actor: str) -> dict:
        """Delete an unused option from a configurable dimension."""
        return call(b.delete_option, dimension, key, actor)

    @mcp.tool()
    def insights() -> dict:
        """What the history teaches: done vs dropped profiles, which dimensions predict the human's
        hindsight value, suggested score weights, decisions the human overrode, regretted drops.
        Read this before judging tasks to match the human's real priorities."""
        return call(b.insights)

    return mcp


def run() -> None:
    build().run()
