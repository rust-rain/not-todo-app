import asyncio
import json
import shutil
import subprocess

import pytest
from fastapi.testclient import TestClient
from typer.testing import CliRunner

from nottodo import cli
from nottodo.api import WEB_DIR, create_app
from nottodo.backend import HttpBackend, LocalBackend
from nottodo.ics import build_calendar
from nottodo.mcp_server import build
from nottodo.service import Conflict, InvalidInput

H = {"X-Actor": "api-test"}


@pytest.fixture
def client(svc):
    return TestClient(create_app(svc, token=""))


def test_rest_crud_flow(client):
    r = client.post("/api/tasks", json={"fields": {"title": "Call Anna", "due_date": "2026-12-06"}}, headers=H)
    assert r.status_code == 201, r.text
    t = r.json()
    assert t["key"] == "T-1" and t["effective_urgency"] == 5
    r = client.patch(f"/api/tasks/{t['id']}", json={"fields": {"importance": 5}, "rationale": "r"}, headers=H)
    assert r.json()["importance"] == 5
    r = client.post(f"/api/tasks/{t['id']}/decision", json={"decision": "do", "rationale": "now"}, headers=H)
    assert r.json()["status"] == "next"
    assert client.post(f"/api/tasks/{t['id']}/comments", json={"text": "hi"}, headers=H).status_code == 201
    assert [e["action"] for e in client.get(f"/api/tasks/{t['id']}/events").json()] == [
        "create",
        "update",
        "decide",
        "comment",
    ]
    assert (
        client.put("/api/focus", json={"task_ids": [t["id"]], "rationale": "go"}, headers=H).json()[0]["focus_rank"]
        == 1
    )
    assert client.get("/api/next").json()[0]["id"] == t["id"]
    assert client.get("/api/tasks", params={"q": "anna"}).json()[0]["id"] == t["id"]
    assert client.get("/api/meta").status_code == 200
    assert "task_fields" in client.get("/api/schema").json()
    assert client.get("/api/activity").json()[0]["action"] == "focus"


def test_rest_errors(client):
    assert client.post("/api/tasks", json={"fields": {"title": "x"}}).status_code == 422  # no actor
    r = client.post("/api/tasks", json={"fields": {"title": "x", "bogus": 1}}, headers=H)
    assert r.status_code == 422 and r.json()["details"][0]["field"] == "bogus"
    assert client.get("/api/tasks/77").status_code == 404
    f = {"title": "x", "external_key": "k1"}
    client.post("/api/tasks", json={"fields": f}, headers=H)
    assert client.post("/api/tasks", json={"fields": f}, headers=H).status_code == 409
    r = client.post("/api/tasks/upsert", json={"fields": {**f, "effort": 1}}, headers=H)
    assert r.json()["created"] is False and r.json()["task"]["effort"] == 1


def test_token_auth(svc):
    c = TestClient(create_app(svc, token="s3cret"))
    assert c.get("/api/tasks").status_code == 401
    assert c.get("/api/tasks", headers={"Authorization": "Bearer s3cret"}).status_code == 200
    assert c.get("/calendar.ics").status_code == 401
    assert c.get("/calendar.ics?token=s3cret").status_code == 200
    assert c.get("/api/health").json()["auth_required"] is True
    assert c.get("/").status_code == 200  # UI shell loads; it asks for the token


def test_web_ui_served(client):
    assert "Not-" in client.get("/").text
    assert client.get("/static/app.js").status_code == 200


def test_http_backend_matches_local(svc):
    tc = TestClient(create_app(svc, token="tok"))
    remote = HttpBackend("http://testserver", token="tok", client=tc)
    t = remote.create_task({"title": "remote task", "tags": ["x"]}, "remote-agent")
    assert remote.get_task(t["id"])["created_by"] == "remote-agent"
    assert remote.upsert_task({"title": "e", "external_key": "gmail:1"}, "remote-agent")["created"] is True
    remote.decide(t["id"], "drop", "nope", "remote-agent")
    assert remote.list_tasks(status=["dropped"])[0]["id"] == t["id"]
    assert len(remote.list_tasks(include_closed=True)) == 2
    with pytest.raises(InvalidInput):
        remote.create_task({"title": "x", "area": "mars"}, "remote-agent")
    with pytest.raises(Conflict):
        remote.create_task({"title": "e", "external_key": "gmail:1"}, "remote-agent")
    assert "BEGIN:VCALENDAR" in remote.ics()


def test_ics_feed(svc):
    svc.create({"title": "Due thing, with comma", "due_date": "2026-12-10", "hard_deadline": True}, "a")
    svc.create({"title": "Slot", "scheduled_start": "2026-12-08T09:00:00", "estimate_minutes": 90}, "a")
    body = build_calendar(svc.list())
    assert "DTSTART;VALUE=DATE:20261210" in body
    assert "SUMMARY:⚠ DUE: Due thing\\, with comma" in body
    assert "DTSTART:20261208T090000" in body and "DTEND:20261208T103000" in body
    assert all(len(line.encode()) <= 75 for line in body.split("\r\n"))


def test_cli_roundtrip(svc, monkeypatch):
    monkeypatch.setattr(cli, "_backend", LocalBackend(svc))
    runner = CliRunner()
    r = runner.invoke(cli.app, ["add", "--json", '{"title": "From CLI", "importance": 4}', "--actor", "codex"])
    assert r.exit_code == 0, r.output
    tid = json.loads(r.output)["id"]
    r = runner.invoke(cli.app, ["decide", str(tid), "do", "-r", "quick win", "-a", "codex"])
    assert json.loads(r.output)["status"] == "next"
    r = runner.invoke(cli.app, ["focus", str(tid), "-r", "first", "-a", "codex"])
    assert json.loads(r.output)[0]["focus_rank"] == 1
    r = runner.invoke(cli.app, ["upsert", "-a", "codex"], input='{"title": "u", "external_key": "x:1"}')
    assert json.loads(r.output)["created"] is True
    r = runner.invoke(cli.app, ["list", "--brief"])
    assert {t["title"] for t in json.loads(r.output)} == {"From CLI", "u"}
    r = runner.invoke(cli.app, ["add", "--json", '{"title": "x"}'], env={"NOTTODO_ACTOR": ""})
    assert r.exit_code == 1


def test_mcp_tools_registered(svc):
    server = build(LocalBackend(svc))
    names = {t.name for t in asyncio.run(server.list_tools())}
    assert {"create_task", "upsert_task", "decide_task", "set_focus", "next_up", "get_schema"} <= names
    result = asyncio.run(server.call_tool("create_task", {"fields": {"title": "via mcp"}, "actor": "claude"}))
    assert "via mcp" in json.dumps(result, default=str)
    assert svc.list()[0]["created_by"] == "claude"
    bad = asyncio.run(server.call_tool("create_task", {"fields": {"title": "x", "nope": 1}, "actor": "claude"}))
    assert "error" in json.dumps(bad, default=str)


def test_ics_keeps_the_instant_of_timezone_aware_slots(svc):
    svc.create({"title": "UTC", "scheduled_start": "2026-12-08T09:00:00Z", "estimate_minutes": 90}, "a")
    slot = {"scheduled_start": "2026-07-08T00:30:00+02:00", "scheduled_end": "2026-07-08T01:00:00+02:00"}
    svc.create({"title": "Berlin summer", **slot}, "a")
    svc.create({"title": "Local", "scheduled_start": "2026-12-09T09:00:00", "estimate_minutes": 30}, "a")
    lines = build_calendar(svc.list()).split("\r\n")
    assert "DTSTART:20261208T090000Z" in lines and "DTEND:20261208T103000Z" in lines
    assert "DTSTART:20260707T223000Z" in lines and "DTEND:20260707T230000Z" in lines
    # no timezone given: stays a floating local time
    assert "DTSTART:20261209T090000" in lines and "DTEND:20261209T093000" in lines


def test_mixed_timezones_are_a_422_not_a_500(client):
    fields = {"title": "x", "scheduled_start": "2026-12-08T09:00:00", "scheduled_end": "2026-12-08T10:00:00Z"}
    r = client.post("/api/tasks", json={"fields": fields}, headers=H)
    assert r.status_code == 422 and "timezone" in r.json()["details"][0]["problem"]


@pytest.mark.skipif(not shutil.which("node"), reason="needs node")
def test_calendar_link_in_the_ui_carries_the_token(svc):
    token = "a+b/c=d&e f%"
    app_js = (WEB_DIR / "app.js").read_text(encoding="utf-8")
    fn = next(line for line in app_js.splitlines() if line.startswith("const calendarFeedUrl"))
    script = f"{fn} console.log(JSON.stringify([calendarFeedUrl('http://testserver', {json.dumps(token)}), "
    script += "calendarFeedUrl('http://testserver', null)]))"
    out = subprocess.run(["node", "-e", script], capture_output=True, text=True, check=True).stdout
    with_token, without = json.loads(out)
    assert without == "http://testserver/calendar.ics"
    client = TestClient(create_app(svc, token=token))
    assert client.get(with_token).status_code == 200
    assert client.get(without).status_code == 401


@pytest.mark.skipif(not shutil.which("node"), reason="needs node")
def test_deep_links_keep_special_characters_in_view_names():
    app_js = (WEB_DIR / "app.js").read_text(encoding="utf-8")
    start = app_js.index("function parseHash(")
    fn = app_js[start : app_js.index("\n}\n", start) + 2]
    names = ["Effort by area", "R&D + ops", "What next?", "100% done #1", "3D: importance × urgency"]
    script = f"const VIEWS = {{ explore: 1, board: 1 }}; let location; {fn}\n"
    script += "const parse = (h) => { location = { hash: h }; const p = parseHash(); "
    script += "return [p.view, p.id, p.params.get('view')]; };"
    script += f"const names = {json.dumps(names)};"
    script += "console.log(JSON.stringify([...names.map((n) => parse('#explore?view=' + encodeURIComponent(n))), "
    script += "parse('#board/12'), parse('#explore?view=What next?'), parse('#nope')]));"
    out = subprocess.run(["node", "-e", script], capture_output=True, text=True, check=True, encoding="utf-8").stdout
    assert json.loads(out) == [
        *(["explore", None, n] for n in names),
        ["board", 12, None],
        ["explore", None, "What next?"],
        [None, None, None],
    ]
