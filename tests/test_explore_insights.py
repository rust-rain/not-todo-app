import json

import pytest
from fastapi.testclient import TestClient

from nottodo.api import create_app
from nottodo.demo import seed
from nottodo.insights import pearson
from nottodo.models import DIMENSIONS
from nottodo.service import Conflict, InvalidInput, NotFound

A = "test-agent"
H = {"X-Actor": "api-test"}
MCP_HEADERS = {"Accept": "application/json, text/event-stream", "Content-Type": "application/json"}


# ---- dimensions & views -------------------------------------------------------
def test_every_dimension_is_a_field_of_the_task_view(svc):
    t = svc.create({"title": "x", "waiting_on_me": ["A", "B"], "source": {"kind": "email"}}, A)
    v = svc.get(t.id)
    assert set(DIMENSIONS) <= set(v)
    assert v["waiting_count"] == 2 and v["source_kind"] == "email" and v["age_days"] == 0


def test_presets_are_valid_and_listed(svc):
    views = svc.list_views()
    assert any(v["config"]["z"] for v in views)  # a 3D preset exists
    for v in views:
        assert v["builtin"]
        for k in ("x", "y", "z", "color"):
            assert v["config"][k] is None or v["config"][k] in DIMENSIONS


def test_save_update_delete_view(svc):
    svc.save_view("Mine", {"x": "project", "y": "effort", "z": "impact"}, A, "3D")
    svc.save_view("Mine", {"x": "project", "y": "importance"}, "other", "changed")
    saved = [v for v in svc.list_views() if not v["builtin"]]
    assert len(saved) == 1 and saved[0]["config"]["y"] == "importance" and saved[0]["created_by"] == "other"
    assert svc.delete_view("Mine", A) == {"deleted": "Mine"}
    with pytest.raises(NotFound):
        svc.delete_view("Mine", A)


def test_view_validation(svc):
    with pytest.raises(InvalidInput):
        svc.save_view("Bad", {"x": "colour_of_sky", "y": "importance"}, A)
    with pytest.raises(InvalidInput):
        svc.save_view("Bad", {"x": "effort", "y": "importance", "size": "project"}, A)  # size must be numeric
    with pytest.raises(InvalidInput):
        svc.save_view("Bad", {"x": "effort", "y": "importance", "scope": "everything"}, A)
    with pytest.raises(Conflict):
        svc.save_view("Eisenhower", {"x": "effort", "y": "importance"}, A)


# ---- learning loop ------------------------------------------------------------
def test_pearson():
    assert pearson([1, 2, 3, 4], [2, 4, 6, 8]) == 1.0
    assert pearson([1, 2, 3, 4], [4, 3, 2, 1]) == -1.0
    assert pearson([1, 1, 1, 1], [1, 2, 3, 4]) is None
    assert pearson([1, 2], [1, 2]) is None  # too few


def test_hindsight_fields_validated(svc):
    t = svc.create({"title": "x"}, A)
    with pytest.raises(InvalidInput):
        svc.update(t.id, {"hindsight_value": 9}, A)
    svc.move(t.id, "done", A)
    assert svc.update(t.id, {"hindsight_value": 4, "hindsight_note": "worth it"}, "human:web").hindsight_value == 4


def test_insights_learn_from_outcomes(svc):
    for imp, hv in [(5, 5), (4, 4), (2, 2), (1, 1), (3, 3)]:
        t = svc.create({"title": f"t{imp}", "importance": imp, "effort": 6 - imp}, A)
        svc.move(t.id, "done", "human:web")
        svc.update(t.id, {"hindsight_value": hv}, "human:web")
    d = svc.create({"title": "meh", "importance": 1}, A)
    svc.decide(d.id, "drop", "no", A)
    svc.update(d.id, {"drop_regretted": True}, "human:web")
    o = svc.create({"title": "override me"}, A)
    svc.decide(o.id, "drop", "agent says no", "codex")
    svc.decide(o.id, "do", "I want it", "human:web")

    ins = svc.insights()
    assert ins["outcomes"]["done"] == 5 and ins["outcomes"]["dropped"] == 1
    top = ins["predictors"][0]
    assert top["dimension"] in ("importance", "effort") and abs(top["r"]) == 1.0
    assert ins["suggested_weights"] is None  # < 8 rated tasks
    assert [x["key"] for x in ins["regretted_drops"]] == [f"T-{d.id}"]
    assert ins["overrides"] == [
        {
            "task_id": o.id,
            "agent": "codex",
            "agent_decision": "drop",
            "human_decision": "do",
            "at": ins["overrides"][0]["at"],
            "why": "I want it",
        }
    ]
    assert any("importance" in f or "effort" in f for f in ins["findings"])


def test_insights_suggest_weights_with_enough_data(svc):
    seed(svc)
    ins = svc.insights()
    assert ins["rated_tasks"] >= 8
    w = ins["suggested_weights"]
    assert w is not None and set(w) == set(ins["current_weights"])
    assert ins["overrides"] and ins["regretted_drops"]


def test_insights_empty_store(svc):
    ins = svc.insights()
    assert ins["outcomes"]["done"] == 0 and ins["predictors"][0]["r"] is None


# ---- REST ---------------------------------------------------------------------
def test_rest_views_and_insights(svc):
    c = TestClient(create_app(svc, token=""))
    assert "numeric" in c.get("/api/dimensions").json()
    r = c.put("/api/views", json={"name": "V", "config": {"x": "area", "y": "score"}}, headers=H)
    assert r.status_code == 200 and r.json()["created_by"] == "api-test"
    assert c.put("/api/views", json={"name": "V", "config": {"x": "nope", "y": "score"}}, headers=H).status_code == 422
    assert any(v["name"] == "V" for v in c.get("/api/views").json())
    assert c.delete("/api/views", params={"name": "V"}, headers=H).json() == {"deleted": "V"}
    assert "findings" in c.get("/api/insights").json()
    js = c.get("/static/vendor/plotly.min.js")
    assert js.status_code == 200 and len(js.content) > 1_000_000
    assert c.get("/static/explore.js").status_code == 200


# ---- remote MCP over HTTP ------------------------------------------------------
def _rpc(method, params=None, id_=1):
    return {"jsonrpc": "2.0", "id": id_, "method": method, "params": params or {}}


def _body(resp):
    text = resp.text
    if resp.headers.get("content-type", "").startswith("text/event-stream"):
        text = "\n".join(line[5:].strip() for line in text.splitlines() if line.startswith("data:"))
    return json.loads(text)


INIT = _rpc(
    "initialize",
    {"protocolVersion": "2025-06-18", "capabilities": {}, "clientInfo": {"name": "pytest", "version": "1"}},
)


def test_remote_mcp_requires_token(svc):
    with TestClient(create_app(svc, token="s3cret")) as c:
        assert c.post("/mcp", json=INIT, headers=MCP_HEADERS).status_code == 401
        r = c.post("/mcp", json=INIT, headers={**MCP_HEADERS, "Authorization": "Bearer s3cret"})
        assert r.status_code == 200, r.text
        assert _body(r)["result"]["serverInfo"]["name"] == "nottodo"


def test_remote_mcp_tools_share_the_store(svc):
    auth = {**MCP_HEADERS, "Authorization": "Bearer tok"}
    with TestClient(create_app(svc, token="tok")) as c:
        c.post("/mcp", json=INIT, headers=auth)
        names = {
            t["name"] for t in _body(c.post("/mcp", json=_rpc("tools/list", id_=2), headers=auth))["result"]["tools"]
        }
        assert {"create_task", "save_view", "insights", "next_up"} <= names
        r = c.post(
            "/mcp",
            headers=auth,
            json=_rpc(
                "tools/call",
                {
                    "name": "create_task",
                    "arguments": {"fields": {"title": "from a remote agent"}, "actor": "openclaw@server"},
                },
                id_=3,
            ),
        )
        assert r.status_code == 200, r.text
    assert svc.list()[0]["created_by"] == "openclaw@server"


def test_remote_mcp_without_token_is_localhost_only(svc):
    with TestClient(create_app(svc, token="")) as c:  # TestClient's Host is "testserver"
        assert c.post("/mcp", json=INIT, headers=MCP_HEADERS).status_code in (403, 421)
    with TestClient(create_app(svc, token="", allowed_hosts=["testserver"])) as c:
        assert c.post("/mcp", json=INIT, headers=MCP_HEADERS).status_code == 200
