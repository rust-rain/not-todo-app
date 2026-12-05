import json
from pathlib import Path

from conftest import NOW
from fastapi.testclient import TestClient
from typer.testing import CliRunner

from nottodo import cli
from nottodo.api import create_app
from nottodo.backend import HttpBackend, LocalBackend
from nottodo.service import TaskService
from nottodo.store import Store

SAMPLE = Path(__file__).parent.parent / "examples" / "sample-tasks.json"


def test_sample_file_imports_cleanly_and_is_idempotent(svc):
    data = json.loads(SAMPLE.read_text())
    first = svc.import_tasks(data, "importer")
    assert first["failed"] == [] and len(first["created"]) == len(data["tasks"])
    again = svc.import_tasks(data, "importer")
    assert again["created"] == [] and again["failed"] == []
    assert len(svc.list(include_closed=True)) == len(data["tasks"])
    dropped = svc.list(status=["dropped"])
    assert [t["title"] for t in dropped] == ["Rewrite personal blog in a new framework"]


def test_import_reports_bad_items_and_keeps_going(svc):
    result = svc.import_tasks([{"title": "ok"}, {"title": "bad", "area": "mars"}, "nope", {"title": "ok2"}], "i")
    assert result["created"] == ["T-1", "T-2"]
    assert [f["index"] for f in result["failed"]] == [1, 2]


def test_export_roundtrip(svc, tmp_path):
    svc.import_tasks(json.loads(SAMPLE.read_text()), "importer")
    exported = svc.export_tasks()
    assert exported["version"] == 1 and len(exported["tasks"]) == 10
    assert "hindsight_value" not in exported["tasks"][0]  # defaults omitted
    other = TaskService(Store(tmp_path / "other.db"), clock=lambda: NOW)
    assert other.import_tasks(exported, "restore")["failed"] == []
    strip = lambda ts: sorted((t["title"], t["status"], t["decision"], t["importance"]) for t in ts)
    assert strip(other.list(include_closed=True)) == strip(svc.list(include_closed=True))
    assert len(svc.export_tasks(include_closed=False)["tasks"]) == 9


def test_import_export_over_http_and_cli(svc, tmp_path, monkeypatch):
    remote = HttpBackend("http://testserver", client=TestClient(create_app(svc, token="")))
    assert remote.import_tasks({"tasks": [{"title": "via http", "external_key": "k:1"}]}, "agent")["created"] == ["T-1"]
    assert remote.export_tasks()["tasks"][0]["external_key"] == "k:1"

    monkeypatch.setattr(cli, "_backend", LocalBackend(svc))
    runner = CliRunner()
    r = runner.invoke(cli.app, ["import", str(SAMPLE), "-a", "codex"])
    assert r.exit_code == 0, r.output
    out = tmp_path / "backup.json"
    r = runner.invoke(cli.app, ["export", "-o", str(out)])
    assert json.loads(r.output)["tasks"] == 11 and out.exists()
    r = runner.invoke(cli.app, ["import", "-", "-a", "codex"], input='[{"title": "x", "importance": 9}]')
    assert r.exit_code == 1 and json.loads(r.output)["failed"][0]["index"] == 0
