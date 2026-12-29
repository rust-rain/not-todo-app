"""`nottodo` CLI. JSON in, JSON out — built for agents with a shell.

Uses the local SQLite file (NOTTODO_DB) or, if NOTTODO_URL is set, a deployed server.
"""

from __future__ import annotations

import json
import os
import sys
from pathlib import Path
from typing import Any

import typer

from .backend import Backend, backend_from_env
from .service import NotToDoError

app = typer.Typer(
    add_completion=False,
    no_args_is_help=True,
    pretty_exceptions_enable=False,
    help="Agent-managed not-to-do list. Start with `nottodo guide`. Writes need --actor or NOTTODO_ACTOR.",
)

_backend: Backend | None = None


def backend() -> Backend:
    global _backend
    if _backend is None:
        _backend = backend_from_env()
    return _backend


def out(data: Any) -> None:
    typer.echo(json.dumps(data, indent=2, ensure_ascii=False, default=str))


def who(actor: str | None) -> str:
    a = actor or os.environ.get("NOTTODO_ACTOR")
    if not a:
        fail("An actor is required for writes: pass --actor 'claude-code@laptop' or set NOTTODO_ACTOR.")
    return a  # type: ignore[return-value]


def fail(message: str, details: Any = None) -> None:
    payload: dict[str, Any] = {"error": message}
    if details:
        payload["details"] = details
    typer.echo(json.dumps(payload, indent=2), err=True)
    raise typer.Exit(1)


def read_json(arg: str | None) -> dict:
    raw = arg if arg not in (None, "-") else sys.stdin.read()
    try:
        data = json.loads(raw)
    except json.JSONDecodeError as e:
        fail(f"Invalid JSON: {e}")
    if not isinstance(data, dict):
        fail("Expected a JSON object.")
    return data


ActorOpt = typer.Option(None, "--actor", "-a", help="Who is writing, e.g. 'codex@wsl' (or NOTTODO_ACTOR)")
RationaleOpt = typer.Option("", "--rationale", "-r", help="Why this change")
JsonOpt = typer.Option(None, "--json", "-j", help="JSON object of task fields; omit or '-' to read stdin")


@app.command()
def guide() -> None:
    """Print the agent guide (AGENTS.md)."""
    path = Path(__file__).resolve().parents[2] / "AGENTS.md"
    if path.exists():
        typer.echo(path.read_text(encoding="utf-8"))
    else:
        out(backend().schema()["workflow"])


@app.command()
def schema() -> None:
    """All task fields, allowed values, score weights and the workflow."""
    out(backend().schema())


@app.command()
def meta() -> None:
    """Projects, tags, people, goals and counts currently in use (reuse them!)."""
    out(backend().meta())


@app.command("list")
def list_(
    status: list[str] | None = typer.Option(None, "--status", "-s", help="Repeatable"),
    project: str | None = None,
    area: str | None = None,
    assignee: str | None = None,
    tag: str | None = None,
    q: str | None = typer.Option(None, "--q", help="Full-text search"),
    decision: str | None = None,
    doable_in: list[str] | None = typer.Option(
        None, "--doable-in", help="Repeatable; matches tasks fitting at least one setting"
    ),
    doable_in_unset: bool = typer.Option(False, "--doable-in-unset", help="Only tasks without a doable_in value"),
    include_closed: bool = typer.Option(False, "--include-closed"),
    sort: str = typer.Option("score", help="score | due | id"),
    brief: bool = typer.Option(False, "--brief", help="Only key fields"),
) -> None:
    """List tasks (open ones by default), sorted by score."""
    tasks = backend().list_tasks(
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
    if brief:
        tasks = [
            {
                k: t[k]
                for k in ("key", "title", "status", "decision", "due_date", "score", "project", "assignee", "doable_in")
            }
            for t in tasks
        ]
    out(tasks)


@app.command()
def get(task_id: int) -> None:
    """One task with score breakdown."""
    out(backend().get_task(task_id))


@app.command()
def add(json_: str | None = JsonOpt, actor: str | None = ActorOpt, rationale: str = RationaleOpt) -> None:
    """Create a task from a JSON object of fields."""
    out(backend().create_task(read_json(json_), who(actor), rationale))


@app.command()
def update(
    task_id: int, json_: str | None = JsonOpt, actor: str | None = ActorOpt, rationale: str = RationaleOpt
) -> None:
    """Change some fields of a task (partial update)."""
    out(backend().update_task(task_id, read_json(json_), who(actor), rationale))


@app.command()
def upsert(json_: str | None = JsonOpt, actor: str | None = ActorOpt, rationale: str = RationaleOpt) -> None:
    """Create or update by external_key (idempotent imports from email, calendar, earnings…)."""
    out(backend().upsert_task(read_json(json_), who(actor), rationale))


@app.command()
def decide(
    task_id: int,
    decision: str = typer.Argument(..., help="do | schedule | delegate | drop | undecided"),
    rationale: str = typer.Option(..., "--rationale", "-r", help="Why (required)"),
    actor: str | None = ActorOpt,
) -> None:
    """Make the call on a task. `drop` puts it on the not-to-do list."""
    out(backend().decide(task_id, decision, rationale, who(actor)))


@app.command()
def move(task_id: int, status: str, actor: str | None = ActorOpt, rationale: str = RationaleOpt) -> None:
    """Move a task to another Kanban column (status)."""
    out(backend().move(task_id, status, who(actor), rationale))


@app.command()
def done(task_id: int, actor: str | None = ActorOpt, rationale: str = RationaleOpt) -> None:
    """Mark a task done."""
    out(backend().move(task_id, "done", who(actor), rationale))


@app.command()
def comment(task_id: int, text: str, actor: str | None = ActorOpt) -> None:
    """Add a note to a task's history."""
    out(backend().comment(task_id, text, who(actor)))


@app.command()
def history(task_id: int) -> None:
    """Who changed what, when and why."""
    out(backend().history(task_id))


@app.command("next")
def next_(
    limit: int = typer.Option(10, "--limit", "-n"),
    project: str | None = None,
    area: str | None = None,
    doable_in: list[str] | None = typer.Option(
        None, "--doable-in", help="Repeatable; matches tasks fitting at least one setting"
    ),
    doable_in_unset: bool = typer.Option(False, "--doable-in-unset", help="Only tasks without a doable_in value"),
) -> None:
    """What the human should do next: agent focus first, then by score."""
    out(backend().next_up(limit, project=project, area=area, doable_in=doable_in, doable_in_unset=doable_in_unset))


@app.command()
def focus(
    task_ids: list[int] = typer.Argument(..., help="Ordered task ids, first = do first"),
    rationale: str = typer.Option(..., "--rationale", "-r"),
    actor: str | None = ActorOpt,
) -> None:
    """Replace the focus list (what the human does next, in order)."""
    out(backend().set_focus(task_ids, rationale, who(actor)))


@app.command()
def insights() -> None:
    """What history teaches: predictors of hindsight value, overrides, regretted drops."""
    out(backend().insights())


@app.command()
def dimensions() -> None:
    """Dimensions you can plot in Explore views."""
    out(backend().dimensions())


@app.command()
def views() -> None:
    """Built-in and saved Explore views."""
    out(backend().list_views())


@app.command("save-view")
def save_view(
    name: str,
    x: str = typer.Option(..., "--x"),
    y: str = typer.Option(..., "--y"),
    z: str | None = typer.Option(None, "--z", help="Set for a 3D view"),
    color: str | None = None,
    size: str | None = None,
    scope: str = typer.Option("open", help="open | closed | all"),
    description: str = "",
    actor: str | None = ActorOpt,
) -> None:
    """Save an Explore view, e.g. `save-view 'Value vs effort' --x effort --y impact --color project`."""
    config = {"x": x, "y": y, "z": z, "color": color, "size": size, "scope": scope}
    out(backend().save_view(name, config, who(actor), description))


@app.command("delete-view")
def delete_view(name: str, actor: str | None = ActorOpt) -> None:
    """Delete a saved view."""
    out(backend().delete_view(name, who(actor)))


@app.command("options")
def options_cmd(dimension: str = typer.Option("doable_in", "--dimension", "-d")) -> None:
    """List configurable options for a dimension (default: doable_in)."""
    out(backend().list_options(dimension))


@app.command("add-option")
def add_option(
    key: str,
    label: str | None = typer.Option(None, "--label", "-l"),
    dimension: str = typer.Option("doable_in", "--dimension", "-d"),
    actor: str | None = ActorOpt,
) -> None:
    """Add an allowed option key (snake_case) to a configurable dimension."""
    out(backend().add_option(dimension, key, who(actor), label))


@app.command("rename-option")
def rename_option(
    old_key: str,
    new_key: str | None = typer.Option(None, "--new-key"),
    label: str | None = typer.Option(None, "--label", "-l"),
    dimension: str = typer.Option("doable_in", "--dimension", "-d"),
    actor: str | None = ActorOpt,
) -> None:
    """Rename an option's key and/or display label; key renames migrate existing tasks."""
    out(backend().rename_option(dimension, old_key, who(actor), new_key, label))


@app.command("delete-option")
def delete_option(
    key: str,
    dimension: str = typer.Option("doable_in", "--dimension", "-d"),
    actor: str | None = ActorOpt,
) -> None:
    """Delete an unused option from a configurable dimension."""
    out(backend().delete_option(dimension, key, who(actor)))


@app.command("import")
def import_(
    file: str = typer.Argument(..., help="JSON file (a list of tasks or {\"tasks\": [...]}); '-' reads stdin"),
    actor: str | None = ActorOpt,
    rationale: str = typer.Option("Imported", "--rationale", "-r"),
) -> None:
    """Import tasks from JSON. Items with external_key are upserted (re-running is safe)."""
    raw = sys.stdin.read() if file == "-" else Path(file).read_text(encoding="utf-8")
    try:
        data = json.loads(raw)
    except json.JSONDecodeError as e:
        fail(f"Invalid JSON: {e}")
    result = backend().import_tasks(data, who(actor), rationale)
    out(result)
    if result["failed"]:
        raise typer.Exit(1)


@app.command()
def export(
    output: Path | None = typer.Option(None, "--output", "-o", help="Write to this file instead of stdout"),
    open_only: bool = typer.Option(False, "--open-only", help="Skip done and dropped tasks"),
) -> None:
    """Export every task's fields as JSON (backup; `nottodo import` reads it back)."""
    data = backend().export_tasks(include_closed=not open_only)
    if output:
        output.write_text(json.dumps(data, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
        out({"written": str(output), "tasks": len(data["tasks"])})
    else:
        out(data)


@app.command()
def ics(output: Path | None = typer.Option(None, "--output", "-o")) -> None:
    """Export an iCalendar file of due dates and scheduled slots."""
    body = backend().ics()
    if output:
        output.write_text(body, encoding="utf-8")
        out({"written": str(output)})
    else:
        typer.echo(body)


@app.command()
def serve(
    host: str = typer.Option("127.0.0.1", help="0.0.0.0 to expose (set NOTTODO_API_TOKEN!)"),
    port: int = 8765,
    reload: bool = False,
) -> None:
    """Run the web UI + REST API."""
    import uvicorn

    if host not in ("127.0.0.1", "localhost") and not os.environ.get("NOTTODO_API_TOKEN"):
        typer.echo("WARNING: exposing the server without NOTTODO_API_TOKEN; anyone can edit your tasks.", err=True)
    uvicorn.run("nottodo.api:create_app", factory=True, host=host, port=port, reload=reload)


@app.command()
def mcp() -> None:
    """Run the MCP server over stdio (for Claude Code, Codex, …)."""
    from .mcp_server import run

    run()


@app.command("seed-demo")
def seed_demo(force: bool = typer.Option(False, "--force", help="Seed even if tasks exist")) -> None:
    """Fill the store with a realistic demo board (local DB only)."""
    from .backend import LocalBackend
    from .demo import seed

    b = backend()
    if not isinstance(b, LocalBackend):
        fail("seed-demo only works against a local DB (unset NOTTODO_URL).")
    out(seed(b.svc, force=force))


def main() -> None:
    try:
        app()
    except NotToDoError as e:
        payload: dict[str, Any] = {"error": e.message}
        if e.details:
            payload["details"] = e.details
        typer.echo(json.dumps(payload, indent=2), err=True)
        sys.exit(1)


if __name__ == "__main__":
    main()
