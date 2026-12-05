"""SQLite persistence: tasks as validated JSON documents + an append-only event log."""

from __future__ import annotations

import json
import os
import sqlite3
import threading
from contextlib import contextmanager
from pathlib import Path

SCHEMA = """
CREATE TABLE IF NOT EXISTS tasks (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    external_key TEXT UNIQUE,
    data TEXT NOT NULL,
    updated_at TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS events (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    task_id INTEGER NOT NULL,
    at TEXT NOT NULL,
    actor TEXT NOT NULL,
    action TEXT NOT NULL,
    changes TEXT NOT NULL DEFAULT '{}',
    rationale TEXT NOT NULL DEFAULT ''
);
CREATE INDEX IF NOT EXISTS idx_events_task ON events(task_id, id);
CREATE TABLE IF NOT EXISTS views (
    name TEXT PRIMARY KEY,
    data TEXT NOT NULL
);
"""


def default_db_path() -> Path:
    return Path(os.environ.get("NOTTODO_DB", "data/nottodo.db"))


class Store:
    def __init__(self, path: str | Path | None = None):
        self.path = str(path) if path is not None else str(default_db_path())
        if self.path != ":memory:":
            Path(self.path).parent.mkdir(parents=True, exist_ok=True)
        self._conn = sqlite3.connect(self.path, check_same_thread=False, isolation_level=None)
        self._conn.row_factory = sqlite3.Row
        self._conn.execute("PRAGMA journal_mode=WAL")
        self._conn.execute("PRAGMA busy_timeout=5000")
        self._conn.executescript(SCHEMA)
        self._lock = threading.RLock()

    @contextmanager
    def transaction(self):
        with self._lock:
            self._conn.execute("BEGIN IMMEDIATE")
            try:
                yield self
            except BaseException:
                self._conn.execute("ROLLBACK")
                raise
            else:
                self._conn.execute("COMMIT")

    # tasks -----------------------------------------------------------------
    def insert_task(self, data: dict) -> int:
        cur = self._conn.execute(
            "INSERT INTO tasks (external_key, data, updated_at) VALUES (?, ?, ?)",
            (data.get("external_key"), "{}", data["updated_at"]),
        )
        task_id = cur.lastrowid
        data["id"] = task_id
        self._conn.execute("UPDATE tasks SET data=? WHERE id=?", (json.dumps(data), task_id))
        return task_id

    def save_task(self, data: dict) -> None:
        self._conn.execute(
            "UPDATE tasks SET external_key=?, data=?, updated_at=? WHERE id=?",
            (data.get("external_key"), json.dumps(data), data["updated_at"], data["id"]),
        )

    def get_task(self, task_id: int) -> dict | None:
        row = self._conn.execute("SELECT data FROM tasks WHERE id=?", (task_id,)).fetchone()
        return json.loads(row["data"]) if row else None

    def find_by_external_key(self, key: str) -> dict | None:
        row = self._conn.execute("SELECT data FROM tasks WHERE external_key=?", (key,)).fetchone()
        return json.loads(row["data"]) if row else None

    def all_tasks(self) -> list[dict]:
        return [json.loads(r["data"]) for r in self._conn.execute("SELECT data FROM tasks ORDER BY id")]

    # saved views -----------------------------------------------------------
    def save_view(self, data: dict) -> None:
        self._conn.execute(
            "INSERT INTO views (name, data) VALUES (?, ?) ON CONFLICT(name) DO UPDATE SET data=excluded.data",
            (data["name"], json.dumps(data)),
        )

    def delete_view(self, name: str) -> bool:
        return self._conn.execute("DELETE FROM views WHERE name=?", (name,)).rowcount > 0

    def views(self) -> list[dict]:
        return [json.loads(r["data"]) for r in self._conn.execute("SELECT data FROM views ORDER BY name")]

    # events ----------------------------------------------------------------
    def add_event(self, task_id: int, at: str, actor: str, action: str, changes: dict, rationale: str) -> None:
        self._conn.execute(
            "INSERT INTO events (task_id, at, actor, action, changes, rationale) VALUES (?, ?, ?, ?, ?, ?)",
            (task_id, at, actor, action, json.dumps(changes, default=str), rationale or ""),
        )

    def events(self, task_id: int | None = None, limit: int = 500) -> list[dict]:
        if task_id is None:
            rows = self._conn.execute("SELECT * FROM events ORDER BY id DESC LIMIT ?", (limit,))
        else:
            rows = self._conn.execute("SELECT * FROM events WHERE task_id=? ORDER BY id", (task_id,))
        return [{**dict(r), "changes": json.loads(r["changes"])} for r in rows]
