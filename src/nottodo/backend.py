"""Backend = what the CLI and MCP server talk to: a local SQLite file or a remote server.

Set NOTTODO_URL (and NOTTODO_TOKEN if the server requires one) to use a deployed server,
so agents on different machines share one task list.
"""

from __future__ import annotations

import os
from typing import Any, Protocol

import httpx

from . import ics as ics_mod
from .service import Conflict, InvalidInput, NotFound, NotToDoError, TaskService, dimensions
from .store import Store


class Backend(Protocol):
    def schema(self) -> dict: ...
    def meta(self) -> dict: ...
    def list_tasks(self, **filters: Any) -> list[dict]: ...
    def get_task(self, task_id: int) -> dict: ...
    def create_task(self, fields: dict, actor: str, rationale: str = "") -> dict: ...
    def update_task(self, task_id: int, patch: dict, actor: str, rationale: str = "") -> dict: ...
    def upsert_task(self, fields: dict, actor: str, rationale: str = "") -> dict: ...
    def decide(self, task_id: int, decision: str, rationale: str, actor: str) -> dict: ...
    def move(self, task_id: int, status: str, actor: str, rationale: str = "") -> dict: ...
    def comment(self, task_id: int, text: str, actor: str) -> dict: ...
    def history(self, task_id: int) -> list[dict]: ...
    def next_up(self, limit: int = 10, **filters: Any) -> list[dict]: ...
    def set_focus(self, task_ids: list[int], rationale: str, actor: str) -> list[dict]: ...
    def ics(self) -> str: ...
    def dimensions(self) -> dict: ...
    def list_views(self) -> list[dict]: ...
    def save_view(self, name: str, config: dict, actor: str, description: str = "") -> dict: ...
    def delete_view(self, name: str, actor: str) -> dict: ...
    def list_options(self, dimension: str = "doable_in") -> list[dict]: ...
    def add_option(self, dimension: str, key: str, actor: str, label: str | None = None) -> dict: ...
    def rename_option(
        self, dimension: str, old_key: str, actor: str, new_key: str | None = None, label: str | None = None
    ) -> dict: ...
    def delete_option(self, dimension: str, key: str, actor: str) -> dict: ...
    def insights(self) -> dict: ...
    def import_tasks(self, items: Any, actor: str, rationale: str = "Imported") -> dict: ...
    def export_tasks(self, include_closed: bool = True) -> dict: ...


class LocalBackend:
    def __init__(self, service: TaskService | None = None):
        self.svc = service or TaskService(Store())

    def schema(self) -> dict:
        return self.svc.schema()

    def meta(self) -> dict:
        return self.svc.meta()

    def list_tasks(self, **filters: Any) -> list[dict]:
        return self.svc.list(**{k: v for k, v in filters.items() if v not in (None, "", [])})

    def get_task(self, task_id: int) -> dict:
        return self.svc.get(task_id)

    def create_task(self, fields: dict, actor: str, rationale: str = "") -> dict:
        return self.svc.view(self.svc.create(fields, actor, rationale))

    def update_task(self, task_id: int, patch: dict, actor: str, rationale: str = "") -> dict:
        return self.svc.view(self.svc.update(task_id, patch, actor, rationale))

    def upsert_task(self, fields: dict, actor: str, rationale: str = "") -> dict:
        task, created = self.svc.upsert(fields, actor, rationale)
        return {"created": created, "task": self.svc.view(task)}

    def decide(self, task_id: int, decision: str, rationale: str, actor: str) -> dict:
        return self.svc.view(self.svc.decide(task_id, decision, rationale, actor))

    def move(self, task_id: int, status: str, actor: str, rationale: str = "") -> dict:
        return self.svc.view(self.svc.move(task_id, status, actor, rationale))

    def comment(self, task_id: int, text: str, actor: str) -> dict:
        return self.svc.comment(task_id, text, actor)

    def history(self, task_id: int) -> list[dict]:
        return self.svc.history(task_id)

    def next_up(self, limit: int = 10, **filters: Any) -> list[dict]:
        return self.svc.next_up(limit, **{k: v for k, v in filters.items() if v not in (None, "", [])})

    def set_focus(self, task_ids: list[int], rationale: str, actor: str) -> list[dict]:
        return self.svc.set_focus(task_ids, rationale, actor)

    def ics(self) -> str:
        return ics_mod.build_calendar(self.svc.list(include_closed=False))

    def dimensions(self) -> dict:
        return dimensions()

    def list_views(self) -> list[dict]:
        return self.svc.list_views()

    def save_view(self, name: str, config: dict, actor: str, description: str = "") -> dict:
        return self.svc.save_view(name, config, actor, description)

    def delete_view(self, name: str, actor: str) -> dict:
        return self.svc.delete_view(name, actor)

    def list_options(self, dimension: str = "doable_in") -> list[dict]:
        return self.svc.list_options(dimension)

    def add_option(self, dimension: str, key: str, actor: str, label: str | None = None) -> dict:
        return self.svc.add_option(dimension, key, actor, label)

    def rename_option(
        self, dimension: str, old_key: str, actor: str, new_key: str | None = None, label: str | None = None
    ) -> dict:
        return self.svc.rename_option(dimension, old_key, actor, new_key, label)

    def delete_option(self, dimension: str, key: str, actor: str) -> dict:
        return self.svc.delete_option(dimension, key, actor)

    def insights(self) -> dict:
        return self.svc.insights()

    def import_tasks(self, items: Any, actor: str, rationale: str = "Imported") -> dict:
        return self.svc.import_tasks(items, actor, rationale)

    def export_tasks(self, include_closed: bool = True) -> dict:
        return self.svc.export_tasks(include_closed)


_ERRORS = {404: NotFound, 409: Conflict, 422: InvalidInput}


class HttpBackend:
    def __init__(self, base_url: str, token: str | None = None, client: httpx.Client | None = None):
        headers = {"Authorization": f"Bearer {token}"} if token else {}
        self.client = client or httpx.Client(base_url=base_url.rstrip("/"), headers=headers, timeout=30)
        if client is not None and token:
            self.client.headers.update(headers)

    def _req(self, method: str, path: str, actor: str | None = None, **kw: Any) -> Any:
        headers = {"X-Actor": actor} if actor else {}
        r = self.client.request(method, path, headers=headers, **kw)
        if r.status_code >= 400:
            try:
                body = r.json()
            except ValueError:
                body = {"message": r.text}
            detail = body.get("detail", body) if isinstance(body, dict) else body
            message = detail.get("message", str(detail)) if isinstance(detail, dict) else str(detail)
            details = detail.get("details") if isinstance(detail, dict) else None
            raise _ERRORS.get(r.status_code, NotToDoError)(f"HTTP {r.status_code}: {message}", details)
        if r.headers.get("content-type", "").startswith("application/json"):
            return r.json()
        return r.text

    def schema(self) -> dict:
        return self._req("GET", "/api/schema")

    def meta(self) -> dict:
        return self._req("GET", "/api/meta")

    def list_tasks(self, **filters: Any) -> list[dict]:
        params = {k: v for k, v in filters.items() if v not in (None, "", [], False)}
        return self._req("GET", "/api/tasks", params=params)

    def get_task(self, task_id: int) -> dict:
        return self._req("GET", f"/api/tasks/{task_id}")

    def create_task(self, fields: dict, actor: str, rationale: str = "") -> dict:
        return self._req("POST", "/api/tasks", actor, json={"fields": fields, "rationale": rationale})

    def update_task(self, task_id: int, patch: dict, actor: str, rationale: str = "") -> dict:
        return self._req("PATCH", f"/api/tasks/{task_id}", actor, json={"fields": patch, "rationale": rationale})

    def upsert_task(self, fields: dict, actor: str, rationale: str = "") -> dict:
        return self._req("POST", "/api/tasks/upsert", actor, json={"fields": fields, "rationale": rationale})

    def decide(self, task_id: int, decision: str, rationale: str, actor: str) -> dict:
        return self._req(
            "POST", f"/api/tasks/{task_id}/decision", actor, json={"decision": decision, "rationale": rationale}
        )

    def move(self, task_id: int, status: str, actor: str, rationale: str = "") -> dict:
        return self.update_task(task_id, {"status": status}, actor, rationale)

    def comment(self, task_id: int, text: str, actor: str) -> dict:
        return self._req("POST", f"/api/tasks/{task_id}/comments", actor, json={"text": text})

    def history(self, task_id: int) -> list[dict]:
        return self._req("GET", f"/api/tasks/{task_id}/events")

    def next_up(self, limit: int = 10, **filters: Any) -> list[dict]:
        params = {k: v for k, v in filters.items() if v not in (None, "", [], False)}
        return self._req("GET", "/api/next", params={"limit": limit, **params})

    def set_focus(self, task_ids: list[int], rationale: str, actor: str) -> list[dict]:
        return self._req("PUT", "/api/focus", actor, json={"task_ids": task_ids, "rationale": rationale})

    def ics(self) -> str:
        return self._req("GET", "/calendar.ics")

    def dimensions(self) -> dict:
        return self._req("GET", "/api/dimensions")

    def list_views(self) -> list[dict]:
        return self._req("GET", "/api/views")

    def save_view(self, name: str, config: dict, actor: str, description: str = "") -> dict:
        return self._req("PUT", "/api/views", actor, json={"name": name, "config": config, "description": description})

    def delete_view(self, name: str, actor: str) -> dict:
        return self._req("DELETE", "/api/views", actor, params={"name": name})

    def list_options(self, dimension: str = "doable_in") -> list[dict]:
        return self._req("GET", f"/api/options/{dimension}")

    def add_option(self, dimension: str, key: str, actor: str, label: str | None = None) -> dict:
        return self._req("POST", f"/api/options/{dimension}", actor, json={"key": key, "label": label})

    def rename_option(
        self, dimension: str, old_key: str, actor: str, new_key: str | None = None, label: str | None = None
    ) -> dict:
        return self._req(
            "PATCH", f"/api/options/{dimension}/{old_key}", actor, json={"new_key": new_key, "label": label}
        )

    def delete_option(self, dimension: str, key: str, actor: str) -> dict:
        return self._req("DELETE", f"/api/options/{dimension}/{key}", actor)

    def insights(self) -> dict:
        return self._req("GET", "/api/insights")

    def import_tasks(self, items: Any, actor: str, rationale: str = "Imported") -> dict:
        option_lists = None
        if isinstance(items, dict) and isinstance(items.get("tasks"), list):
            option_lists = items.get("option_lists")
            items = items["tasks"]
        if not isinstance(items, list):
            raise InvalidInput('Import expects a JSON list of tasks, or {"tasks": [...]}.')
        payload: dict[str, Any] = {"tasks": items, "rationale": rationale}
        if option_lists is not None:
            payload["option_lists"] = option_lists
        return self._req("POST", "/api/import", actor, json=payload)

    def export_tasks(self, include_closed: bool = True) -> dict:
        return self._req("GET", "/api/export", params={"include_closed": include_closed})


def backend_from_env() -> Backend:
    url = os.environ.get("NOTTODO_URL")
    if url:
        return HttpBackend(url, os.environ.get("NOTTODO_TOKEN"))
    return LocalBackend()
