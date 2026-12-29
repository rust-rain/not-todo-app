"""SQLite persistence: tasks as validated JSON documents + an append-only event log."""

from __future__ import annotations

import json
import os
import sqlite3
import threading
from contextlib import contextmanager
from pathlib import Path

from .models import DEFAULT_OPTION_LISTS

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
CREATE TABLE IF NOT EXISTS option_lists (
    dimension TEXT NOT NULL,
    key TEXT NOT NULL,
    label TEXT NOT NULL,
    position INTEGER NOT NULL DEFAULT 0,
    PRIMARY KEY (dimension, key)
);
CREATE TABLE IF NOT EXISTS settings (
    key TEXT PRIMARY KEY,
    value TEXT NOT NULL
);
"""


def default_db_path() -> Path:
    return Path(os.environ.get("NOTTODO_DB", "data/nottodo.db"))


class Store:
    """One connection shared by all threads. Every statement runs under `_lock`, which a transaction
    holds until it commits, so no thread sees another one's uncommitted changes. Other processes have
    their own connection; WAL mode and BEGIN IMMEDIATE keep them apart."""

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
        self._seed_default_options()

    def _seed_default_options(self) -> None:
        """Seed neutral defaults once per dimension so deleted defaults never reappear on restart."""
        with self.transaction():
            for dimension, defaults in DEFAULT_OPTION_LISTS.items():
                marker = f"seeded_options:{dimension}"
                seen = self._conn.execute("SELECT value FROM settings WHERE key=?", (marker,)).fetchone()
                if seen is not None:
                    continue
                count = self._conn.execute(
                    "SELECT COUNT(*) FROM option_lists WHERE dimension=?", (dimension,)
                ).fetchone()[0]
                if count == 0:
                    self._conn.executemany(
                        "INSERT INTO option_lists (dimension, key, label, position) VALUES (?, ?, ?, ?)",
                        [(dimension, key, label, pos) for pos, (key, label) in enumerate(defaults)],
                    )
                self._conn.execute("INSERT INTO settings (key, value) VALUES (?, ?)", (marker, "1"))

    @contextmanager
    def transaction(self):
        """All or nothing. Can be nested: a failing inner transaction undoes only its own changes."""
        with self._lock:
            nested = self._conn.in_transaction
            self._conn.execute("SAVEPOINT nested" if nested else "BEGIN IMMEDIATE")
            try:
                yield self
                self._conn.execute("RELEASE nested" if nested else "COMMIT")
            except BaseException:
                # A failed COMMIT must not stay open: later writes would nest in it and never be saved.
                # On some errors (e.g. disk full) SQLite has already rolled back by itself.
                if self._conn.in_transaction:
                    self._conn.execute("ROLLBACK TO nested" if nested else "ROLLBACK")
                    if nested:
                        self._conn.execute("RELEASE nested")
                raise

    @contextmanager
    def read_snapshot(self):
        """Consistent multi-statement read snapshot across threads and WAL processes."""
        with self._lock:
            if self._conn.in_transaction:
                yield self
                return
            self._conn.execute("BEGIN")
            try:
                yield self
            finally:
                if self._conn.in_transaction:
                    self._conn.execute("ROLLBACK")

    def _read(self, sql: str, params: tuple = ()) -> list[sqlite3.Row]:
        with self._lock:
            return self._conn.execute(sql, params).fetchall()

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
        rows = self._read("SELECT data FROM tasks WHERE id=?", (task_id,))
        return json.loads(rows[0]["data"]) if rows else None

    def find_by_external_key(self, key: str) -> dict | None:
        rows = self._read("SELECT data FROM tasks WHERE external_key=?", (key,))
        return json.loads(rows[0]["data"]) if rows else None

    def all_tasks(self) -> list[dict]:
        return [json.loads(r["data"]) for r in self._read("SELECT data FROM tasks ORDER BY id")]

    # saved views -----------------------------------------------------------
    def save_view(self, data: dict) -> None:
        self._conn.execute(
            "INSERT INTO views (name, data) VALUES (?, ?) ON CONFLICT(name) DO UPDATE SET data=excluded.data",
            (data["name"], json.dumps(data)),
        )

    def delete_view(self, name: str) -> bool:
        return self._conn.execute("DELETE FROM views WHERE name=?", (name,)).rowcount > 0

    def views(self) -> list[dict]:
        return [json.loads(r["data"]) for r in self._read("SELECT data FROM views ORDER BY name")]

    # configurable option lists ---------------------------------------------
    def options(self, dimension: str) -> list[dict]:
        rows = self._read(
            "SELECT key, label, position FROM option_lists WHERE dimension=? ORDER BY position, key",
            (dimension,),
        )
        return [dict(r) for r in rows]

    def get_option(self, dimension: str, key: str) -> dict | None:
        rows = self._read(
            "SELECT key, label, position FROM option_lists WHERE dimension=? AND key=?",
            (dimension, key),
        )
        return dict(rows[0]) if rows else None

    def next_option_position(self, dimension: str) -> int:
        rows = self._read(
            "SELECT COALESCE(MAX(position), -1) + 1 AS next_pos FROM option_lists WHERE dimension=?",
            (dimension,),
        )
        return int(rows[0]["next_pos"])

    def insert_option(self, dimension: str, key: str, label: str, position: int) -> None:
        self._conn.execute(
            "INSERT INTO option_lists (dimension, key, label, position) VALUES (?, ?, ?, ?)",
            (dimension, key, label, position),
        )

    def update_option(self, dimension: str, old_key: str, new_key: str, label: str) -> None:
        self._conn.execute(
            "UPDATE option_lists SET key=?, label=? WHERE dimension=? AND key=?",
            (new_key, label, dimension, old_key),
        )

    def delete_option(self, dimension: str, key: str) -> bool:
        return self._conn.execute("DELETE FROM option_lists WHERE dimension=? AND key=?", (dimension, key)).rowcount > 0

    # events ----------------------------------------------------------------
    def add_event(self, task_id: int, at: str, actor: str, action: str, changes: dict, rationale: str) -> None:
        self._conn.execute(
            "INSERT INTO events (task_id, at, actor, action, changes, rationale) VALUES (?, ?, ?, ?, ?, ?)",
            (task_id, at, actor, action, json.dumps(changes, default=str), rationale or ""),
        )

    def events(self, task_id: int | None = None, limit: int = 500) -> list[dict]:
        if task_id is None:
            rows = self._read("SELECT * FROM events ORDER BY id DESC LIMIT ?", (limit,))
        else:
            rows = self._read("SELECT * FROM events WHERE task_id=? ORDER BY id", (task_id,))
        return [{**dict(r), "changes": json.loads(r["changes"])} for r in rows]
