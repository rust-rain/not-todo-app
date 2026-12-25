import json
from pathlib import Path

from conftest import NOW
from fastapi.testclient import TestClient
from typer.testing import CliRunner

from nottodo import cli
from nottodo.api import create_app
from nottodo.backend import HttpBackend, LocalBackend
from nottodo.models import EDITABLE_FIELDS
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
    assert set(exported["tasks"][0]) == {"id", *EDITABLE_FIELDS}  # complete, or a restore can't reset a field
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


def _graph(svc):
    """{title: titles it depends on}, independent of ids."""
    tasks = {t["id"]: t for t in svc.list(include_closed=True)}
    return {t["title"]: sorted(tasks[d]["title"] for d in t["depends_on"]) for t in tasks.values()}


def _diamond(svc):
    for title in ("a", "b", "c"):
        svc.create({"title": title, "external_key": f"k:{title}"} if title == "c" else {"title": title}, "x")
    svc.update(1, {"depends_on": [2, 3]}, "x")  # points forward: 2 and 3 come later in the export
    svc.update(3, {"depends_on": [2]}, "x")


def test_export_import_keeps_dependencies(svc, tmp_path):
    _diamond(svc)
    exported = json.loads(json.dumps(svc.export_tasks()))
    other = TaskService(Store(tmp_path / "other.db"), clock=lambda: NOW)
    other.create({"title": "already here"}, "x")  # shifts every id
    result = other.import_tasks(exported, "restore")
    assert result == {"created": ["T-2", "T-3", "T-4"], "updated": [], "failed": []}
    assert _graph(other) == {**_graph(svc), "already here": []}
    assert _graph(svc) == {"a": ["b", "c"], "b": [], "c": ["b"]}


def test_reimport_with_external_keys_changes_nothing(svc):
    svc.create({"title": "a", "external_key": "k:a"}, "x")
    svc.create({"title": "b", "external_key": "k:b"}, "x")
    svc.update(1, {"depends_on": [2]}, "x")
    before = len(svc.recent_activity())
    assert svc.import_tasks(svc.export_tasks(), "restore")["updated"] == ["T-1", "T-2"]
    assert len(svc.recent_activity()) == before


def test_open_only_export_leaves_out_dependencies_on_closed_tasks(svc, tmp_path):
    _diamond(svc)
    svc.move(2, "done", "x")
    other = TaskService(Store(tmp_path / "other.db"), clock=lambda: NOW)
    assert other.import_tasks(svc.export_tasks(include_closed=False), "restore")["failed"] == []
    assert _graph(other) == {"a": ["c"], "c": []}


def test_import_reports_dependencies_it_cannot_restore(svc):
    svc.create({"title": "unrelated"}, "x")  # T-1 here is not task 1 of the file
    result = svc.import_tasks(
        [
            {"id": 1, "title": "bad", "area": "mars"},
            {"id": 2, "title": "good"},
            {"id": 3, "title": "needs both", "depends_on": [1, 2]},
            {"id": 3, "title": "same id again"},
            {"id": "x", "title": "id is not a number"},
            {"id": 6, "title": "bad deps", "depends_on": "2"},
        ],
        "i",
    )
    assert result["created"] == ["T-2", "T-3"]
    assert _graph(svc) == {"unrelated": [], "good": [], "needs both": ["good"]}
    failed = {f["index"]: f["error"] for f in result["failed"]}
    assert sorted(failed) == [0, 2, 3, 4, 5]
    assert "T-3" in failed[2] and "1" in failed[2]


def test_import_without_ids_depends_on_existing_tasks(svc):
    svc.create({"title": "existing"}, "x")
    result = svc.import_tasks([{"title": "new", "depends_on": [1]}, {"title": "lost", "depends_on": [99]}], "i")
    assert result["created"] == ["T-2"] and [f["index"] for f in result["failed"]] == [1]
    assert _graph(svc) == {"existing": [], "new": ["existing"]}


def test_restore_resets_fields_that_changed_since_the_backup(svc):
    svc.create({"title": "plain", "external_key": "k:1"}, "x")
    svc.create({"title": "dropped", "external_key": "k:2"}, "x")
    svc.decide(2, "drop", "Not worth it", "x")
    backup = json.loads(json.dumps(svc.export_tasks()))
    changes = {"importance": 5, "due_date": "2027-01-01", "tags": ["later"], "depends_on": [2], "status": "done"}
    svc.update(1, changes, "x")
    svc.move(2, "backlog", "x")
    assert svc.import_tasks(backup, "restore", "Restored")["failed"] == []
    assert svc.export_tasks()["tasks"] == backup["tasks"]


def test_partial_import_leaves_other_fields_alone(svc):
    svc.create({"title": "x", "external_key": "k:1", "importance": 5}, "x")
    svc.import_tasks([{"title": "x", "external_key": "k:1", "effort": 1}], "i")
    assert (svc.get(1)["importance"], svc.get(1)["effort"]) == (5, 1)
