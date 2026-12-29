"""The server shares one SQLite connection between threads; agents may also share the file."""

import sqlite3
import threading
import time
from concurrent.futures import ThreadPoolExecutor

import pytest
from conftest import NOW

from nottodo.service import InvalidInput, TaskService
from nottodo.store import Store

A = "test-agent"


def test_reads_never_see_uncommitted_changes(svc):
    task = svc.create({"title": "before"}, A)
    seen = []
    readers = [
        threading.Thread(target=lambda: seen.append([t["title"] for t in svc.list()])),
        threading.Thread(target=lambda: seen.append([svc.get(task.id)["title"]])),
        threading.Thread(target=lambda: seen.append([svc.store.find_by_external_key("k") or "before"])),
        threading.Thread(target=lambda: seen.append(["before"] * len(svc.recent_activity()))),
    ]
    with pytest.raises(RuntimeError), svc.store.transaction():
        data = svc.store.get_task(task.id)
        svc.store.save_task({**data, "title": "uncommitted", "external_key": "k"})
        svc.store.add_event(task.id, NOW.isoformat(), A, "update", {}, "")
        for r in readers:
            r.start()
        for r in readers:
            r.join(0.1)
        raise RuntimeError("roll back")
    for r in readers:
        r.join(5)
    assert seen == [["before"]] * len(readers)


@pytest.mark.parametrize("shared_connection", [True, False], ids=["one server", "two processes"])
def test_concurrent_upserts_of_a_new_key_create_one_task(tmp_path, monkeypatch, shared_connection):
    lookup = Store.find_by_external_key

    def slow_lookup(self, key):
        found = lookup(self, key)
        time.sleep(0.1)  # widen the gap between lookup and write
        return found

    monkeypatch.setattr(Store, "find_by_external_key", slow_lookup)
    first = TaskService(Store(tmp_path / "t.db"), clock=lambda: NOW)
    second = first if shared_connection else TaskService(Store(tmp_path / "t.db"), clock=lambda: NOW)
    fields = {"title": "Reply to Anna", "external_key": "gmail:1"}
    with ThreadPoolExecutor(2) as pool:
        runs = [pool.submit(s.upsert, {**fields, "importance": i}, f"agent-{i}") for i, s in [(4, first), (5, second)]]
        results = [r.result() for r in runs]
    assert sorted(created for _, created in results) == [False, True]
    assert len(first.list()) == 1


def test_failed_nested_transaction_keeps_the_outer_one(svc):
    with svc.store.transaction():
        svc.create({"title": "kept"}, A)
        with pytest.raises(InvalidInput), svc.store.transaction():
            svc.create({"title": "rolled back"}, A)
            raise InvalidInput("nope")
    assert [t["title"] for t in svc.list()] == ["kept"]


def test_failed_commit_does_not_swallow_later_writes(svc):
    class FailingCommit:
        """The real connection, but the first COMMIT fails like on a full disk."""

        def __init__(self, conn):
            self._real, self.failed = conn, False

        def __getattr__(self, name):
            return getattr(self._real, name)

        def execute(self, sql, *args):
            if sql == "COMMIT" and not self.failed:
                self.failed = True
                raise sqlite3.OperationalError("disk I/O error")
            return self._real.execute(sql, *args)

    svc.store._conn = FailingCommit(svc.store._conn)
    with pytest.raises(sqlite3.OperationalError):
        svc.create({"title": "lost, and the caller knows"}, A)
    svc.create({"title": "saved"}, A)
    assert [t["title"] for t in TaskService(Store(svc.store.path)).list()] == ["saved"]


@pytest.mark.parametrize("shared_connection", [True, False], ids=["one server", "two processes"])
def test_export_is_consistent_during_concurrent_option_rename(tmp_path, monkeypatch, shared_connection):
    first = TaskService(Store(tmp_path / "t.db"), clock=lambda: NOW)
    second = first if shared_connection else TaskService(Store(tmp_path / "t.db"), clock=lambda: NOW)
    first.add_option("doable_in", "train", A, "On the train")
    first.create({"title": "Read offline", "doable_in": ["train"]}, A)

    tasks_read = threading.Event()
    orig_all_tasks = first.store.all_tasks

    def slow_all_tasks():
        rows = orig_all_tasks()
        if not tasks_read.is_set():
            tasks_read.set()
            time.sleep(0.15)  # widen window between reading tasks and option_lists
        return rows

    monkeypatch.setattr(first.store, "all_tasks", slow_all_tasks)

    def rename_after_task_read():
        assert tasks_read.wait(timeout=5)
        second.rename_option("doable_in", "train", "renamer", new_key="rail", label="Rail")

    with ThreadPoolExecutor(2) as pool:
        exp_future = pool.submit(first.export_tasks)
        ren_future = pool.submit(rename_after_task_read)
        backup = exp_future.result()
        ren_future.result()

    exported_keys = {o["key"] for o in backup["option_lists"]["doable_in"]}
    task_keys = set(backup["tasks"][0]["doable_in"])
    assert task_keys <= exported_keys

    restored = TaskService(Store(tmp_path / "restored.db"), clock=lambda: NOW)
    res = restored.import_tasks(backup, "restore")
    assert res["failed"] == []
    assert len(restored.list()) == 1
