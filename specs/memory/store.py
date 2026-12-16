"""SQLite-backed persistent cross-phase memory store with full audit trail."""

from __future__ import annotations

import json
import sqlite3
import time
from pathlib import Path
from typing import Any, Dict, List, Optional


class CrossPhaseMemoryStore:
    """Stores validated phase checkpoints and audit events across phases."""

    def __init__(self, db_path: str | Path = ":memory:") -> None:
        self._db_path = str(db_path)
        self._conn = sqlite3.connect(self._db_path, check_same_thread=False)
        self._conn.row_factory = sqlite3.Row
        self._init_schema()

    def _init_schema(self) -> None:
        self._conn.executescript(
            """
            CREATE TABLE IF NOT EXISTS checkpoints (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                run_id TEXT NOT NULL,
                phase TEXT NOT NULL,
                attempt INTEGER NOT NULL DEFAULT 1,
                payload_json TEXT NOT NULL,
                created_at REAL NOT NULL
            );
            CREATE INDEX IF NOT EXISTS idx_checkpoints_run ON checkpoints(run_id, phase);

            CREATE TABLE IF NOT EXISTS audit_log (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                run_id TEXT NOT NULL,
                event_type TEXT NOT NULL,
                detail_json TEXT NOT NULL,
                created_at REAL NOT NULL
            );
            CREATE INDEX IF NOT EXISTS idx_audit_run ON audit_log(run_id);
            """
        )
        self._conn.commit()

    def save_checkpoint(
        self, run_id: str, phase: str, payload: Dict[str, Any], attempt: int = 1
    ) -> None:
        self._conn.execute(
            "INSERT INTO checkpoints (run_id, phase, attempt, payload_json, created_at) VALUES (?, ?, ?, ?, ?)",
            (run_id, phase, attempt, json.dumps(payload), time.time()),
        )
        self._conn.commit()

    def get_checkpoint(self, run_id: str, phase: str) -> Optional[Dict[str, Any]]:
        row = self._conn.execute(
            "SELECT payload_json FROM checkpoints WHERE run_id = ? AND phase = ? ORDER BY id DESC LIMIT 1",
            (run_id, phase),
        ).fetchone()
        if not row:
            return None
        return json.loads(row["payload_json"])

    def get_run_history(self, run_id: str) -> List[Dict[str, Any]]:
        rows = self._conn.execute(
            "SELECT phase, attempt, payload_json, created_at FROM checkpoints WHERE run_id = ? ORDER BY id ASC",
            (run_id,),
        ).fetchall()
        return [
            {
                "phase": r["phase"],
                "attempt": r["attempt"],
                "payload": json.loads(r["payload_json"]),
                "created_at": r["created_at"],
            }
            for r in rows
        ]

    def log_audit(self, run_id: str, event_type: str, detail: Dict[str, Any]) -> None:
        self._conn.execute(
            "INSERT INTO audit_log (run_id, event_type, detail_json, created_at) VALUES (?, ?, ?, ?)",
            (run_id, event_type, json.dumps(detail), time.time()),
        )
        self._conn.commit()

    def get_audit_trail(self, run_id: str) -> List[Dict[str, Any]]:
        rows = self._conn.execute(
            "SELECT event_type, detail_json, created_at FROM audit_log WHERE run_id = ? ORDER BY id ASC",
            (run_id,),
        ).fetchall()
        return [
            {
                "event_type": r["event_type"],
                "detail": json.loads(r["detail_json"]),
                "created_at": r["created_at"],
            }
            for r in rows
        ]

    def close(self) -> None:
        self._conn.close()
