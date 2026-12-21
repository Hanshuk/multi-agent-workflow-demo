"""SQLite persistence: runs, audit log, memory/context, approval queue."""
from __future__ import annotations

import json
import sqlite3
import threading
from datetime import datetime, timezone
from pathlib import Path


def _now() -> str:
    return datetime.now(timezone.utc).isoformat(timespec="seconds")


SCHEMA = """
CREATE TABLE IF NOT EXISTS runs (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    task TEXT NOT NULL,
    state TEXT NOT NULL,
    plan TEXT NOT NULL DEFAULT '[]',
    draft TEXT NOT NULL DEFAULT '',
    confidence REAL,
    created_at TEXT NOT NULL,
    updated_at TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS audit_log (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    run_id INTEGER NOT NULL REFERENCES runs(id),
    actor TEXT NOT NULL,
    event TEXT NOT NULL,
    detail TEXT NOT NULL DEFAULT '',
    created_at TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS memory (
    session_id TEXT NOT NULL,
    key TEXT NOT NULL,
    value TEXT NOT NULL,
    updated_at TEXT NOT NULL,
    PRIMARY KEY (session_id, key)
);
CREATE TABLE IF NOT EXISTS approvals (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    run_id INTEGER NOT NULL REFERENCES runs(id),
    reason TEXT NOT NULL,
    status TEXT NOT NULL DEFAULT 'pending',
    decided_by TEXT,
    created_at TEXT NOT NULL,
    decided_at TEXT
);
"""


class Store:
    """Thread-safe-enough SQLite store for a single-process demo."""

    def __init__(self, db_path: str | Path = ":memory:"):
        self._lock = threading.Lock()
        self._conn = sqlite3.connect(str(db_path), check_same_thread=False)
        self._conn.row_factory = sqlite3.Row
        with self._lock:
            self._conn.executescript(SCHEMA)
            self._conn.commit()

    # -- runs -------------------------------------------------------------
    def create_run(self, task: str) -> int:
        with self._lock:
            cur = self._conn.execute(
                "INSERT INTO runs (task, state, created_at, updated_at) VALUES (?, 'RECEIVED', ?, ?)",
                (task, _now(), _now()),
            )
            self._conn.commit()
            return int(cur.lastrowid)

    def update_run(self, run_id: int, **fields) -> None:
        allowed = {"state", "plan", "draft", "confidence"}
        updates = {k: v for k, v in fields.items() if k in allowed}
        if not updates:
            return
        if "plan" in updates and not isinstance(updates["plan"], str):
            updates["plan"] = json.dumps(updates["plan"])
        assignments = ", ".join(f"{k} = ?" for k in updates)
        with self._lock:
            self._conn.execute(
                f"UPDATE runs SET {assignments}, updated_at = ? WHERE id = ?",
                (*updates.values(), _now(), run_id),
            )
            self._conn.commit()

    def get_run(self, run_id: int) -> dict | None:
        with self._lock:
            row = self._conn.execute("SELECT * FROM runs WHERE id = ?", (run_id,)).fetchone()
        return self._run_dict(row) if row else None

    def list_runs(self, limit: int = 50) -> list[dict]:
        with self._lock:
            rows = self._conn.execute(
                "SELECT * FROM runs ORDER BY id DESC LIMIT ?", (limit,)
            ).fetchall()
        return [self._run_dict(r) for r in rows]

    @staticmethod
    def _run_dict(row: sqlite3.Row) -> dict:
        data = dict(row)
        try:
            data["plan"] = json.loads(data["plan"])
        except (TypeError, json.JSONDecodeError):
            data["plan"] = []
        return data

    # -- audit ------------------------------------------------------------
    def audit(self, run_id: int, actor: str, event: str, detail: str = "") -> None:
        with self._lock:
            self._conn.execute(
                "INSERT INTO audit_log (run_id, actor, event, detail, created_at) VALUES (?, ?, ?, ?, ?)",
                (run_id, actor, event, detail, _now()),
            )
            self._conn.commit()

    def audit_for(self, run_id: int) -> list[dict]:
        with self._lock:
            rows = self._conn.execute(
                "SELECT * FROM audit_log WHERE run_id = ? ORDER BY id", (run_id,)
            ).fetchall()
        return [dict(r) for r in rows]

    # -- memory / context ---------------------------------------------------
    def remember(self, session_id: str, key: str, value: str) -> None:
        with self._lock:
            self._conn.execute(
                "INSERT INTO memory (session_id, key, value, updated_at) VALUES (?, ?, ?, ?) "
                "ON CONFLICT(session_id, key) DO UPDATE SET value = excluded.value, "
                "updated_at = excluded.updated_at",
                (session_id, key, value, _now()),
            )
            self._conn.commit()

    def recall(self, session_id: str) -> dict[str, str]:
        with self._lock:
            rows = self._conn.execute(
                "SELECT key, value FROM memory WHERE session_id = ?", (session_id,)
            ).fetchall()
        return {r["key"]: r["value"] for r in rows}

    # -- approvals ----------------------------------------------------------
    def enqueue_approval(self, run_id: int, reason: str) -> int:
        with self._lock:
            cur = self._conn.execute(
                "INSERT INTO approvals (run_id, reason, created_at) VALUES (?, ?, ?)",
                (run_id, reason, _now()),
            )
            self._conn.commit()
            return int(cur.lastrowid)

    def pending_approvals(self) -> list[dict]:
        with self._lock:
            rows = self._conn.execute(
                "SELECT a.*, r.task, r.draft, r.confidence FROM approvals a "
                "JOIN runs r ON r.id = a.run_id WHERE a.status = 'pending' ORDER BY a.id"
            ).fetchall()
        return [dict(r) for r in rows]

    def decide_approval(self, approval_id: int, approved: bool, decided_by: str = "human") -> dict | None:
        status = "approved" if approved else "rejected"
        with self._lock:
            row = self._conn.execute(
                "SELECT * FROM approvals WHERE id = ? AND status = 'pending'", (approval_id,)
            ).fetchone()
            if row is None:
                return None
            self._conn.execute(
                "UPDATE approvals SET status = ?, decided_by = ?, decided_at = ? WHERE id = ?",
                (status, decided_by, _now(), approval_id),
            )
            self._conn.commit()
            return {**dict(row), "status": status}
