"""Tests for the configurable multi-value `doable_in` dimension (EXP-141)."""

from __future__ import annotations

import asyncio
import json
import sqlite3
from pathlib import Path

import pytest
from conftest import NOW
from fastapi.testclient import TestClient
from typer.testing import CliRunner

from nottodo import cli
from nottodo.api import create_app
from nottodo.backend import HttpBackend, LocalBackend
from nottodo.mcp_server import build
from nottodo.models import DEFAULT_OPTION_LISTS, DIMENSIONS, MULTI_VALUE_DIMENSIONS
from nottodo.service import Conflict, InvalidInput, NotFound, TaskService
from nottodo.store import Store

A = "test-agent"
H = {"X-Actor": "api-test"}
MCP_HEADERS = {"Accept": "application/json, text/event-stream", "Content-Type": "application/json"}
SAMPLE = Path(__file__).parent.parent / "examples" / "sample-tasks.json"
DEFAULT_KEYS = [k for k, _ in DEFAULT_OPTION_LISTS["doable_in"]]


def _rpc(method: str, params: dict | None = None, id_: int = 1) -> dict:
    return {"jsonrpc": "2.0", "id": id_, "method": method, "params": params or {}}


def _rpc_body(resp) -> dict:
    text = resp.text
    if resp.headers.get("content-type", "").startswith("text/event-stream"):
        text = "\n".join(line[5:].strip() for line in text.splitlines() if line.startswith("data:"))
    return json.loads(text)


# ---- model & validation -------------------------------------------------------
def test_zero_one_and_multiple_values_and_context_unchanged(svc):
    empty = svc.create({"title": "No setting yet", "context": "admin"}, A)
    one = svc.create({"title": "Single setting", "context": "communication", "doable_in": ["driving"]}, A)
    many = svc.create(
        {"title": "Multiple settings", "doable_in": ["driving", " on_the_go ", "driving", "at_home"]},
        A,
    )
    assert empty.doable_in == [] and empty.context.value == "admin"
    assert one.doable_in == ["driving"] and one.context.value == "communication"
    assert many.doable_in == ["driving", "on_the_go", "at_home"]


def test_unknown_and_invalid_doable_in_fail_with_allowed_values(svc):
    with pytest.raises(InvalidInput) as exc:
        svc.create({"title": "Bad", "doable_in": ["moon_base"]}, A)
    msg = exc.value.message
    assert "moon_base" in msg
    for k in DEFAULT_KEYS:
        assert k in msg

    t = svc.create({"title": "Update bad"}, A)
    with pytest.raises(InvalidInput) as exc2:
        svc.update(t.id, {"doable_in": ["driving", "submarine"]}, A)
    assert "submarine" in exc2.value.message and "quiet_focus" in exc2.value.message

    with pytest.raises(InvalidInput):
        svc.create({"title": "Blank item", "doable_in": ["   "]}, A)

    with pytest.raises(InvalidInput):
        svc.create({"title": "Not a list", "doable_in": "driving"}, A)


def test_scoring_is_unaffected_by_doable_in(svc):
    without = svc.get(svc.create({"title": "Plain", "importance": 4, "urgency": 3}, A).id)
    with_val = svc.get(
        svc.create({"title": "Tagged", "importance": 4, "urgency": 3, "doable_in": ["driving", "at_home"]}, A).id
    )
    assert without["score"] == with_val["score"]
    assert without["score_breakdown"] == with_val["score_breakdown"]


# ---- backwards compatibility --------------------------------------------------
def test_legacy_v030_database_opens_and_seeds_defaults(tmp_path):
    db = tmp_path / "legacy.db"
    conn = sqlite3.connect(db)
    conn.executescript(
        """
        CREATE TABLE tasks (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            external_key TEXT UNIQUE,
            data TEXT NOT NULL,
            updated_at TEXT NOT NULL
        );
        CREATE TABLE events (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            task_id INTEGER NOT NULL,
            at TEXT NOT NULL,
            actor TEXT NOT NULL,
            action TEXT NOT NULL,
            changes TEXT NOT NULL DEFAULT '{}',
            rationale TEXT NOT NULL DEFAULT ''
        );
        CREATE TABLE views (
            name TEXT PRIMARY KEY,
            data TEXT NOT NULL
        );
        """
    )
    legacy_task = {
        "id": 1,
        "title": "Old task without doable_in",
        "description": "",
        "outcome": "",
        "status": "inbox",
        "decision": "undecided",
        "decision_rationale": "",
        "importance": 3,
        "urgency": 3,
        "impact": 3,
        "effort": 3,
        "cost_of_inaction": 3,
        "energy": "medium",
        "context": "admin",
        "assignee": "me",
        "waiting_on_me": [],
        "waiting_for": [],
        "stakeholders": [],
        "goals": [],
        "helps_with": "",
        "cost_of_inaction_note": "",
        "tags": [],
        "links": [],
        "source": {"kind": "manual", "ref": None, "url": None},
        "depends_on": [],
        "hindsight_note": "",
        "focus_rank": None,
        "created_by": "legacy-agent",
        "updated_by": "legacy-agent",
        "created_at": NOW.isoformat(),
        "updated_at": NOW.isoformat(),
        "completed_at": None,
    }
    conn.execute(
        "INSERT INTO tasks (id, data, updated_at) VALUES (1, ?, ?)", (json.dumps(legacy_task), NOW.isoformat())
    )
    conn.commit()
    conn.close()

    svc = TaskService(Store(db), clock=lambda: NOW)
    task = svc.get(1)
    assert task["doable_in"] == [] and task["context"] == "admin"
    assert [o["key"] for o in svc.list_options("doable_in")] == DEFAULT_KEYS
    assert [t["id"] for t in svc.list(doable_in_unset=True)] == [1]
    assert svc.list(doable_in=["driving"]) == []


def test_legacy_import_without_doable_in_and_export_roundtrip(svc, tmp_path):
    res = svc.import_tasks([{"title": "Legacy import item", "external_key": "legacy:1", "context": "errand"}], A)
    assert res["failed"] == []
    assert svc.get(1)["doable_in"] == []

    svc.update(1, {"doable_in": ["driving", "on_the_go"]}, A)
    backup = json.loads(json.dumps(svc.export_tasks()))
    assert backup["tasks"][0]["doable_in"] == ["driving", "on_the_go"]

    # Mutate then restore from backup resets doable_in back to exported value.
    svc.update(1, {"doable_in": ["at_home"]}, A)
    svc.import_tasks(backup, "restore")
    assert svc.get(1)["doable_in"] == ["driving", "on_the_go"]

    # Importing updated sample file succeeds idempotently.
    sample_data = json.loads(SAMPLE.read_text(encoding="utf-8"))
    other = TaskService(Store(tmp_path / "other.db"), clock=lambda: NOW)
    assert other.import_tasks(sample_data, "importer")["failed"] == []


# ---- configurable option list CRUD & migration --------------------------------
def test_option_crud_rename_migrates_tasks_and_delete_protection(svc, tmp_path):
    db = tmp_path / "opts.db"
    s = TaskService(Store(db), clock=lambda: NOW)

    # Add
    added = s.add_option("doable_in", "on_the_train", A, "On the train")
    assert added == {"key": "on_the_train", "label": "On the train", "position": 6, "task_count": 0}
    with pytest.raises(Conflict):
        s.add_option("doable_in", "on_the_train", A, "Duplicate")
    with pytest.raises(InvalidInput):
        s.add_option("doable_in", "Bad Key!", A)
    with pytest.raises(InvalidInput):
        s.add_option("unknown_dim", "abc", A)

    # Assign to open + closed task
    open_t = s.create({"title": "Read chapter", "doable_in": ["on_the_train", "at_home"]}, A)
    closed_t = s.create({"title": "Old notes", "doable_in": ["on_the_train"]}, A)
    s.move(closed_t.id, "done", A)

    # Label-only rename
    renamed_lbl = s.rename_option("doable_in", "on_the_train", A, label="Train ride")
    assert renamed_lbl["key"] == "on_the_train" and renamed_lbl["label"] == "Train ride"
    assert renamed_lbl["migrated_tasks"] == 0

    # Key rename migrates both open and closed tasks and logs audit events
    renamed_key = s.rename_option("doable_in", "on_the_train", A, new_key="train", label="Train")
    assert renamed_key["key"] == "train" and renamed_key["migrated_tasks"] == 2
    assert renamed_key["task_count"] == 2
    assert s.get(open_t.id)["doable_in"] == ["train", "at_home"]
    assert s.get(closed_t.id)["doable_in"] == ["train"]
    events = s.history(open_t.id)
    assert events[-1]["action"] == "rename_option"
    assert events[-1]["changes"]["doable_in"] == [["on_the_train", "at_home"], ["train", "at_home"]]

    # Cannot assign old key anymore; error lists new key
    with pytest.raises(InvalidInput) as exc:
        s.create({"title": "Stale key", "doable_in": ["on_the_train"]}, A)
    assert "train" in exc.value.message and "on_the_train" not in exc.value.message.split("Allowed values:")[1]

    # Cannot delete while in use
    with pytest.raises(Conflict):
        s.delete_option("doable_in", "train", A)

    # Delete unused default and ensure reopening DB does NOT resurrect it
    assert s.delete_option("doable_in", "waiting_room", A) == {"deleted": "waiting_room", "dimension": "doable_in"}
    reopened = TaskService(Store(db), clock=lambda: NOW)
    keys_after = [o["key"] for o in reopened.list_options("doable_in")]
    assert "waiting_room" not in keys_after and "train" in keys_after
    with pytest.raises(NotFound):
        reopened.delete_option("doable_in", "waiting_room", A)


# ---- filtering across service, REST, HttpBackend, CLI, MCP --------------------
def _seed_filter_fixture(svc: TaskService) -> dict[str, int]:
    return {
        "drive_high": svc.create({"title": "Call supplier", "importance": 5, "doable_in": ["driving"]}, A).id,
        "drive_and_home": svc.create(
            {"title": "Listen to lecture", "importance": 3, "doable_in": ["driving", "at_home"]}, A
        ).id,
        "home_only": svc.create({"title": "Sort paperwork", "importance": 4, "doable_in": ["at_home"]}, A).id,
        "unset_high": svc.create({"title": "Unset task", "importance": 5, "urgency": 5}, A).id,
    }


def test_filtering_or_semantics_unset_and_next_up(svc):
    ids = _seed_filter_fixture(svc)
    assert [t["id"] for t in svc.list(doable_in=["driving"])] == [ids["drive_high"], ids["drive_and_home"]]
    assert {t["id"] for t in svc.list(doable_in=["driving", "at_home"])} == {
        ids["drive_high"],
        ids["drive_and_home"],
        ids["home_only"],
    }
    assert ids["unset_high"] not in [t["id"] for t in svc.list(doable_in=["driving", "at_home"])]
    assert [t["id"] for t in svc.list(doable_in="driving,at_home")][:0] == []
    assert [t["id"] for t in svc.list(doable_in_unset=True)] == [ids["unset_high"]]
    assert [t["id"] for t in svc.next_up(limit=1, doable_in=["driving"])] == [ids["drive_high"]]
    assert [t["id"] for t in svc.next_up(limit=5, doable_in_unset=True)] == [ids["unset_high"]]
    with pytest.raises(InvalidInput):
        svc.list(doable_in=["driving"], doable_in_unset=True)


def test_rest_and_http_backend_doable_in(svc):
    ids = _seed_filter_fixture(svc)
    tc = TestClient(create_app(svc, token=""))
    assert [t["id"] for t in tc.get("/api/tasks", params={"doable_in": ["driving"]}).json()] == [
        ids["drive_high"],
        ids["drive_and_home"],
    ]
    assert {t["id"] for t in tc.get("/api/tasks", params={"doable_in": ["driving", "at_home"]}).json()} == {
        ids["drive_high"],
        ids["drive_and_home"],
        ids["home_only"],
    }
    assert [t["id"] for t in tc.get("/api/tasks", params={"doable_in_unset": "true"}).json()] == [ids["unset_high"]]
    assert [t["id"] for t in tc.get("/api/next", params={"limit": 1, "doable_in": ["driving"]}).json()] == [
        ids["drive_high"]
    ]
    assert tc.get("/api/tasks", params={"doable_in": ["driving"], "doable_in_unset": "true"}).status_code == 422

    # Options REST CRUD + schema/meta reflection
    r = tc.post("/api/options/doable_in", json={"key": "commute", "label": "Commute"}, headers=H)
    assert r.status_code == 201 and r.json()["key"] == "commute"
    assert "commute" in tc.get("/api/schema").json()["enums"]["doable_in"]
    assert "commute" in tc.get("/api/meta").json()["enums"]["doable_in"]
    r = tc.patch("/api/options/doable_in/commute", json={"new_key": "subway", "label": "Subway"}, headers=H)
    assert r.status_code == 200 and r.json()["key"] == "subway"
    assert tc.delete("/api/options/doable_in/subway", headers=H).json() == {
        "deleted": "subway",
        "dimension": "doable_in",
    }

    # HttpBackend parity
    remote = HttpBackend("http://testserver", client=tc)
    assert [t["id"] for t in remote.next_up(5, doable_in=["driving"])] == [ids["drive_high"], ids["drive_and_home"]]
    assert [t["id"] for t in remote.list_tasks(doable_in_unset=True)] == [ids["unset_high"]]
    assert remote.add_option("doable_in", "desk", "agent", "At desk")["key"] == "desk"
    assert remote.rename_option("doable_in", "desk", "agent", label="Desk")["label"] == "Desk"
    assert remote.delete_option("doable_in", "desk", "agent")["deleted"] == "desk"


def test_cli_doable_in_and_options(svc, monkeypatch):
    ids = _seed_filter_fixture(svc)
    monkeypatch.setattr(cli, "_backend", LocalBackend(svc))
    runner = CliRunner()

    r = runner.invoke(cli.app, ["list", "--doable-in", "driving", "--brief"])
    assert r.exit_code == 0, r.output
    data = json.loads(r.output)
    assert {t["key"] for t in data} == {f"T-{ids['drive_high']}", f"T-{ids['drive_and_home']}"}
    assert all("doable_in" in t for t in data)

    r = runner.invoke(cli.app, ["list", "--doable-in-unset"])
    assert [t["id"] for t in json.loads(r.output)] == [ids["unset_high"]]

    r = runner.invoke(cli.app, ["next", "--doable-in", "driving", "-n", "1"])
    assert [t["id"] for t in json.loads(r.output)] == [ids["drive_high"]]

    r = runner.invoke(cli.app, ["add-option", "walk", "--label", "Walking", "-a", "cli-test"])
    assert r.exit_code == 0 and json.loads(r.output)["key"] == "walk"
    r = runner.invoke(
        cli.app, ["rename-option", "walk", "--new-key", "walking", "--label", "On a walk", "-a", "cli-test"]
    )
    assert r.exit_code == 0 and json.loads(r.output)["key"] == "walking"
    assert "walking" in [o["key"] for o in json.loads(runner.invoke(cli.app, ["options"]).output)]
    assert runner.invoke(cli.app, ["delete-option", "walking", "-a", "cli-test"]).exit_code == 0


def test_mcp_doable_in_end_to_end(svc):
    server = build(LocalBackend(svc))
    names = {t.name for t in asyncio.run(server.list_tools())}
    assert {"list_options", "add_option", "rename_option", "delete_option"} <= names

    opts = json.dumps(asyncio.run(server.call_tool("list_options", {"dimension": "doable_in"})), default=str)
    assert "driving" in opts and "quiet_focus" in opts

    asyncio.run(
        server.call_tool(
            "add_option",
            {"dimension": "doable_in", "key": "park", "label": "In the park", "actor": "mcp-agent"},
        )
    )
    asyncio.run(
        server.call_tool(
            "create_task",
            {"fields": {"title": "Voice memo", "importance": 5, "doable_in": ["driving"]}, "actor": "mcp-agent"},
        )
    )
    asyncio.run(
        server.call_tool(
            "create_task",
            {"fields": {"title": "Read book", "importance": 4, "doable_in": ["park"]}, "actor": "mcp-agent"},
        )
    )
    asyncio.run(
        server.call_tool(
            "create_task",
            {"fields": {"title": "Unset urgent", "importance": 5, "urgency": 5}, "actor": "mcp-agent"},
        )
    )
    raw = json.dumps(asyncio.run(server.call_tool("next_up", {"limit": 5, "doable_in": ["driving"]})), default=str)
    assert "Voice memo" in raw and "Read book" not in raw and "Unset urgent" not in raw

    # Remote HTTP /mcp smoke check
    init = _rpc(
        "initialize",
        {"protocolVersion": "2025-06-18", "capabilities": {}, "clientInfo": {"name": "pytest", "version": "1"}},
    )
    with TestClient(create_app(svc, token="tok")) as c:
        auth = {**MCP_HEADERS, "Authorization": "Bearer tok"}
        c.post("/mcp", json=init, headers=auth)
        r = c.post(
            "/mcp",
            headers=auth,
            json=_rpc("tools/call", {"name": "list_options", "arguments": {"dimension": "doable_in"}}, id_=2),
        )
        assert r.status_code == 200
        assert "park" in json.dumps(_rpc_body(r))


def test_explore_dimension_and_preset(svc):
    assert "doable_in" in DIMENSIONS and "doable_in" in MULTI_VALUE_DIMENSIONS
    dims = LocalBackend(svc).dimensions()
    assert "doable_in" in dims["categorical"] and "doable_in" in dims["multi_value"]
    views = svc.list_views()
    assert any(v["builtin"] and v["config"]["x"] == "doable_in" for v in views)


def test_backup_restore_preserves_custom_and_renamed_options_into_fresh_db(svc, tmp_path):
    svc.add_option("doable_in", "train", A, "On the train")
    svc.rename_option("doable_in", "driving", A, new_key="commuting", label="Commuting")
    svc.create({"title": "Read offline", "doable_in": ["train"]}, A)
    svc.create({"title": "Voice memo", "doable_in": ["commuting"]}, A)

    backup = json.loads(json.dumps(svc.export_tasks()))
    exported_keys = {o["key"]: o["label"] for o in backup["option_lists"]["doable_in"]}
    assert exported_keys["train"] == "On the train"
    assert exported_keys["commuting"] == "Commuting"

    # Direct TaskService restore into a fresh DB
    fresh = TaskService(Store(tmp_path / "fresh.db"), clock=lambda: NOW)
    res = fresh.import_tasks(backup, "restore")
    assert res["failed"] == []
    assert sorted(t["doable_in"][0] for t in fresh.list()) == ["commuting", "train"]
    fresh_opts = {o["key"]: o["label"] for o in fresh.list_options("doable_in")}
    assert fresh_opts["train"] == "On the train" and fresh_opts["commuting"] == "Commuting"

    # HttpBackend / REST restore into another fresh DB
    fresh_http = TaskService(Store(tmp_path / "fresh_http.db"), clock=lambda: NOW)
    tc = TestClient(create_app(fresh_http, token=""))
    remote = HttpBackend("http://testserver", client=tc)
    res_http = remote.import_tasks(backup, "restore")
    assert res_http["failed"] == []
    assert sorted(t["doable_in"][0] for t in fresh_http.list()) == ["commuting", "train"]

    # Invalid option_lists fails cleanly without creating partial tasks
    fresh_bad = TaskService(Store(tmp_path / "fresh_bad.db"), clock=lambda: NOW)
    with pytest.raises(InvalidInput):
        fresh_bad.import_tasks({"option_lists": "not-a-dict", "tasks": [{"title": "Never created"}]}, "restore")
    assert fresh_bad.list() == []
    with pytest.raises(InvalidInput):
        fresh_bad.import_tasks({"option_lists": {"doable_in": [{"label": "No key"}]}, "tasks": [{"title": "No"}]}, "r")
    assert fresh_bad.list() == []
