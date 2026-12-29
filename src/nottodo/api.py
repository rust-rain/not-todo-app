"""FastAPI server: REST API for agents, web UI for the human, ICS feed for calendars."""

# No `from __future__ import annotations` here: FastAPI must resolve the locally defined
# `Actor` dependency annotation at runtime.
import hmac
import os
from contextlib import asynccontextmanager
from pathlib import Path
from typing import Annotated, Any

from fastapi import Depends, FastAPI, Header, HTTPException, Query, Request
from fastapi.responses import FileResponse, JSONResponse, Response
from fastapi.staticfiles import StaticFiles
from mcp.server.transport_security import TransportSecuritySettings
from pydantic import BaseModel, Field
from starlette.routing import Route

from . import __version__
from . import ics as ics_mod
from .backend import LocalBackend
from .mcp_server import build as build_mcp
from .service import InvalidInput, NotToDoError, TaskService, dimensions
from .store import Store

WEB_DIR = Path(__file__).parent / "web"
LOCAL_HOSTS = ["127.0.0.1:*", "localhost:*", "[::1]:*"]


class _TokenGuard:
    """Pure ASGI bearer-token check (keeps MCP's streaming responses intact)."""

    def __init__(self, app: Any, token: str | None):
        self.app, self.token = app, token

    async def __call__(self, scope: dict, receive: Any, send: Any) -> None:
        if self.token and scope["type"] == "http":
            supplied = dict(scope["headers"]).get(b"authorization", b"").decode().removeprefix("Bearer ").strip()
            if not hmac.compare_digest(supplied, self.token):
                resp = JSONResponse(
                    {"error": "Unauthorized", "message": "Send Authorization: Bearer <NOTTODO_API_TOKEN>"},
                    status_code=401,
                    headers={"WWW-Authenticate": "Bearer"},
                )
                await resp(scope, receive, send)
                return
        await self.app(scope, receive, send)


def _mcp_security(token: str | None, extra_hosts: list[str]) -> TransportSecuritySettings:
    if token:
        # The bearer token already defeats DNS rebinding; allow any Host so it works behind a domain.
        return TransportSecuritySettings(enable_dns_rebinding_protection=False)
    return TransportSecuritySettings(
        enable_dns_rebinding_protection=True,
        allowed_hosts=LOCAL_HOSTS + extra_hosts,
        allowed_origins=[f"http://{h}" for h in LOCAL_HOSTS] + [f"https://{h}" for h in extra_hosts],
    )


class ViewBody(BaseModel):
    name: str
    config: dict[str, Any]
    description: str = ""


class OptionCreateBody(BaseModel):
    key: str
    label: str | None = None


class OptionRenameBody(BaseModel):
    new_key: str | None = None
    label: str | None = None


class WriteBody(BaseModel):
    fields: dict[str, Any]
    rationale: str = ""


class DecisionBody(BaseModel):
    decision: str
    rationale: str = ""


class CommentBody(BaseModel):
    text: str


class ImportBody(BaseModel):
    tasks: list[Any]
    rationale: str = "Imported"
    option_lists: dict[str, Any] | None = None


class FocusBody(BaseModel):
    task_ids: list[int] = Field(description="Ordered: first = do first")
    rationale: str


def create_app(
    service: TaskService | None = None,
    token: str | None = None,
    allowed_hosts: list[str] | None = None,
) -> FastAPI:
    svc = service or TaskService(Store())
    token = token if token is not None else os.environ.get("NOTTODO_API_TOKEN") or None
    if allowed_hosts is None:
        allowed_hosts = [h.strip() for h in os.environ.get("NOTTODO_ALLOWED_HOSTS", "").split(",") if h.strip()]

    # Remote MCP (Streamable HTTP, stateless) sharing this process's TaskService.
    mcp_server = build_mcp(LocalBackend(svc))
    mcp_http = mcp_server.streamable_http_app(
        stateless_http=True, transport_security=_mcp_security(token, allowed_hosts)
    )

    @asynccontextmanager
    async def lifespan(_: FastAPI):
        async with mcp_server.session_manager.run():
            yield

    app = FastAPI(
        lifespan=lifespan,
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
        return svc.schema()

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
        doable_in: Annotated[list[str] | None, Query()] = None,
        doable_in_unset: bool = False,
        include_closed: bool = False,
        sort: str = "score",
    ) -> list[dict]:
        return svc.list(
            status, project, area, assignee, tag, q, decision, doable_in, doable_in_unset, include_closed, sort
        )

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
        doable_in: Annotated[list[str] | None, Query()] = None,
        doable_in_unset: bool = False,
    ) -> list[dict]:
        filters = {
            k: v
            for k, v in {
                "project": project,
                "area": area,
                "tag": tag,
                "q": q,
                "doable_in": doable_in,
                "doable_in_unset": doable_in_unset,
            }.items()
            if v not in (None, "", [], False)
        }
        return svc.next_up(limit, **filters)

    @app.put("/api/focus", dependencies=[Auth])
    def set_focus(body: FocusBody, who: Actor) -> list[dict]:
        return svc.set_focus(body.task_ids, body.rationale, who)

    @app.get("/api/dimensions", dependencies=[Auth])
    def get_dimensions() -> dict:
        return dimensions()

    @app.get("/api/views", dependencies=[Auth])
    def list_views() -> list[dict]:
        return svc.list_views()

    @app.put("/api/views", dependencies=[Auth])
    def save_view(body: ViewBody, who: Actor) -> dict:
        return svc.save_view(body.name, body.config, who, body.description)

    @app.delete("/api/views", dependencies=[Auth])
    def delete_view(name: str, who: Actor) -> dict:
        return svc.delete_view(name, who)

    @app.get("/api/options/{dimension}", dependencies=[Auth])
    def list_options(dimension: str) -> list[dict]:
        return svc.list_options(dimension)

    @app.post("/api/options/{dimension}", dependencies=[Auth], status_code=201)
    def add_option(dimension: str, body: OptionCreateBody, who: Actor) -> dict:
        return svc.add_option(dimension, body.key, who, body.label)

    @app.patch("/api/options/{dimension}/{key}", dependencies=[Auth])
    def rename_option(dimension: str, key: str, body: OptionRenameBody, who: Actor) -> dict:
        return svc.rename_option(dimension, key, who, body.new_key, body.label)

    @app.delete("/api/options/{dimension}/{key}", dependencies=[Auth])
    def delete_option(dimension: str, key: str, who: Actor) -> dict:
        return svc.delete_option(dimension, key, who)

    @app.get("/api/insights", dependencies=[Auth])
    def insights() -> dict:
        return svc.insights()

    @app.post("/api/import", dependencies=[Auth])
    def import_tasks(body: ImportBody, who: Actor) -> dict:
        """Create tasks from a list; items with external_key are upserted. Failures are reported per item."""
        return svc.import_tasks(body.tasks, who, body.rationale, option_lists=body.option_lists)

    @app.get("/api/export", dependencies=[Auth])
    def export_tasks(include_closed: bool = True) -> dict:
        """Every task's id and editable fields, in the format /api/import reads (backup, moving servers)."""
        return svc.export_tasks(include_closed)

    @app.get("/static/vendor/plotly.min.js", include_in_schema=False)
    def plotly_js() -> FileResponse:
        import plotly

        return FileResponse(
            Path(plotly.__file__).parent / "package_data" / "plotly.min.js",
            media_type="application/javascript",
            headers={"Cache-Control": "public, max-age=86400"},
        )

    app.router.routes.append(Route("/mcp", endpoint=_TokenGuard(mcp_http.routes[0].app, token)))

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
