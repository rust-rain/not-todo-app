"""FastAPI server: REST API for agents, web UI for the human, ICS feed for calendars."""

# No `from __future__ import annotations` here: FastAPI must resolve the locally defined
# `Actor` dependency annotation at runtime.
import hmac
import os
from pathlib import Path
from typing import Annotated, Any

from fastapi import Depends, FastAPI, Header, HTTPException, Query, Request
from fastapi.responses import FileResponse, JSONResponse, Response
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel, Field

from . import __version__
from . import ics as ics_mod
from .service import InvalidInput, NotToDoError, TaskService, schema
from .store import Store

WEB_DIR = Path(__file__).parent / "web"


class WriteBody(BaseModel):
    fields: dict[str, Any]
    rationale: str = ""


class DecisionBody(BaseModel):
    decision: str
    rationale: str = ""


class CommentBody(BaseModel):
    text: str


class FocusBody(BaseModel):
    task_ids: list[int] = Field(description="Ordered: first = do first")
    rationale: str


def create_app(service: TaskService | None = None, token: str | None = None) -> FastAPI:
    svc = service or TaskService(Store())
    token = token if token is not None else os.environ.get("NOTTODO_API_TOKEN") or None

    app = FastAPI(
        title="Not-To-Do API",
        version=__version__,
        description=(
            "Agent-managed not-to-do list. Agents capture, enrich, judge and select tasks; the human reviews. "
            "Start with GET /api/schema. Every write needs an X-Actor header (e.g. 'claude-code@laptop')."
        ),
    )

    @app.exception_handler(NotToDoError)
    async def _err(_: Request, exc: NotToDoError) -> JSONResponse:
        return JSONResponse(exc.to_dict(), status_code=exc.status_code)

    def auth(authorization: Annotated[str | None, Header()] = None) -> None:
        if not token:
            return
        supplied = (authorization or "").removeprefix("Bearer ").strip()
        if not hmac.compare_digest(supplied, token):
            raise HTTPException(401, "Missing or invalid bearer token", headers={"WWW-Authenticate": "Bearer"})

    def actor(x_actor: Annotated[str | None, Header()] = None) -> str:
        if not x_actor or not x_actor.strip():
            raise InvalidInput("Header X-Actor is required for writes, e.g. 'claude-code@laptop' or 'human:web'.")
        return x_actor.strip()

    Auth = Depends(auth)
    Actor = Annotated[str, Depends(actor)]

    @app.get("/api/health")
    def health() -> dict:
        return {"ok": True, "version": __version__, "auth_required": bool(token)}

    @app.get("/api/schema", dependencies=[Auth])
    def get_schema() -> dict:
        return schema()

    @app.get("/api/meta", dependencies=[Auth])
    def meta() -> dict:
        return svc.meta()

    @app.get("/api/tasks", dependencies=[Auth])
    def list_tasks(
        status: Annotated[list[str] | None, Query()] = None,
        project: str | None = None,
        area: str | None = None,
        assignee: str | None = None,
        tag: str | None = None,
        q: str | None = None,
        decision: str | None = None,
        include_closed: bool = False,
        sort: str = "score",
    ) -> list[dict]:
        return svc.list(status, project, area, assignee, tag, q, decision, include_closed, sort)

    @app.post("/api/tasks", dependencies=[Auth], status_code=201)
    def create_task(body: WriteBody, who: Actor) -> dict:
        return svc.view(svc.create(body.fields, who, body.rationale))

    @app.post("/api/tasks/upsert", dependencies=[Auth])
    def upsert_task(body: WriteBody, who: Actor) -> dict:
        task, created = svc.upsert(body.fields, who, body.rationale)
        return {"created": created, "task": svc.view(task)}

    @app.get("/api/tasks/{task_id}", dependencies=[Auth])
    def get_task(task_id: int) -> dict:
        return svc.get(task_id)

    @app.patch("/api/tasks/{task_id}", dependencies=[Auth])
    def update_task(task_id: int, body: WriteBody, who: Actor) -> dict:
        return svc.view(svc.update(task_id, body.fields, who, body.rationale))

    @app.post("/api/tasks/{task_id}/decision", dependencies=[Auth])
    def decide(task_id: int, body: DecisionBody, who: Actor) -> dict:
        return svc.view(svc.decide(task_id, body.decision, body.rationale, who))

    @app.post("/api/tasks/{task_id}/comments", dependencies=[Auth], status_code=201)
    def comment(task_id: int, body: CommentBody, who: Actor) -> dict:
        return svc.comment(task_id, body.text, who)

    @app.get("/api/tasks/{task_id}/events", dependencies=[Auth])
    def events(task_id: int) -> list[dict]:
        return svc.history(task_id)

    @app.get("/api/activity", dependencies=[Auth])
    def activity(limit: int = 50) -> list[dict]:
        return svc.recent_activity(limit)

    @app.get("/api/next", dependencies=[Auth])
    def next_up(
        limit: int = 10,
        project: str | None = None,
        area: str | None = None,
        tag: str | None = None,
        q: str | None = None,
    ) -> list[dict]:
        filters = {k: v for k, v in {"project": project, "area": area, "tag": tag, "q": q}.items() if v}
        return svc.next_up(limit, **filters)

    @app.put("/api/focus", dependencies=[Auth])
    def set_focus(body: FocusBody, who: Actor) -> list[dict]:
        return svc.set_focus(body.task_ids, body.rationale, who)

    @app.get("/calendar.ics")
    def calendar(
        token_q: Annotated[str | None, Query(alias="token")] = None,
        authorization: Annotated[str | None, Header()] = None,
    ) -> Response:
        # Calendar apps can only pass the token in the URL; agents may use the header.
        supplied = token_q or (authorization or "").removeprefix("Bearer ").strip()
        if token and not hmac.compare_digest(supplied, token):
            raise HTTPException(401, "Add ?token=<NOTTODO_API_TOKEN> to the feed URL")
        body = ics_mod.build_calendar(svc.list())
        return Response(body, media_type="text/calendar; charset=utf-8")

    @app.get("/", include_in_schema=False)
    def index() -> FileResponse:
        return FileResponse(WEB_DIR / "index.html")

    app.mount("/static", StaticFiles(directory=WEB_DIR), name="static")
    return app
