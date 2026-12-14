"""Local SQLite + FTS5 storage for ContextFlame sessions, turns, and compressed tool archives."""

from __future__ import annotations

import json
import re
import sqlite3
import time
from contextlib import contextmanager
from pathlib import Path
from typing import Any, Iterator


class SessionStore:
    def __init__(self, db_path: str | Path):
        self.db_path = Path(db_path)
        self.db_path.parent.mkdir(parents=True, exist_ok=True)
        self._init_db()

    @contextmanager
    def _connect(self) -> Iterator[sqlite3.Connection]:
        """Open a connection, commit on success, and always close it (Windows file locks)."""
        conn = sqlite3.connect(self.db_path)
        conn.row_factory = sqlite3.Row
        try:
            yield conn
            conn.commit()
        finally:
            conn.close()

    def _init_db(self) -> None:
        with self._connect() as conn:
            conn.execute(
                """
                CREATE TABLE IF NOT EXISTS turns (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    session_id TEXT NOT NULL,
                    created_at REAL NOT NULL,
                    provider TEXT NOT NULL,
                    model TEXT NOT NULL,
                    total_tokens INTEGER NOT NULL,
                    raw_tokens INTEGER NOT NULL DEFAULT 0,
                    tokens_saved INTEGER NOT NULL DEFAULT 0,
                    dollars_saved REAL NOT NULL DEFAULT 0.0,
                    context_window INTEGER NOT NULL,
                    utilization_pct REAL NOT NULL,
                    estimated_cost_usd REAL NOT NULL,
                    buckets_json TEXT NOT NULL,
                    segments_json TEXT NOT NULL,
                    alerts_json TEXT NOT NULL
                )
                """
            )
            conn.execute(
                """
                CREATE VIRTUAL TABLE IF NOT EXISTS tool_archive_fts USING fts5(
                    session_id,
                    source,
                    raw_text
                )
                """
            )

    def record_turn(
        self,
        session_id: str,
        analysis: dict[str, Any],
        archived_chunks: list[dict[str, Any]] | None = None,
    ) -> int:
        with self._connect() as conn:
            cur = conn.execute(
                """
                INSERT INTO turns (
                    session_id, created_at, provider, model, total_tokens,
                    raw_tokens, tokens_saved, dollars_saved,
                    context_window, utilization_pct, estimated_cost_usd,
                    buckets_json, segments_json, alerts_json
                ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                """,
                (
                    session_id,
                    time.time(),
                    analysis["provider"],
                    analysis["model"],
                    analysis["total_tokens"],
                    analysis.get("raw_tokens", analysis["total_tokens"]),
                    analysis.get("tokens_saved", 0),
                    analysis.get("dollars_saved", 0.0),
                    analysis["context_window"],
                    analysis["utilization_pct"],
                    analysis["estimated_cost_usd"],
                    json.dumps(analysis["buckets"]),
                    json.dumps(analysis["segments"]),
                    json.dumps(analysis["alerts"]),
                ),
            )
            for chunk in archived_chunks or []:
                conn.execute(
                    "INSERT INTO tool_archive_fts (session_id, source, raw_text) VALUES (?, ?, ?)",
                    (session_id, chunk["source"], chunk["raw_text"]),
                )
            return int(cur.lastrowid)

    @staticmethod
    def _sanitize_fts_query(query: str) -> str:
        tokens = re.findall(r"[A-Za-z0-9_]+", query)
        return " ".join(f'"{t}"' for t in tokens)

    def search_archive(self, query: str, session_id: str | None = None, limit: int = 10) -> list[dict[str, Any]]:
        safe_q = self._sanitize_fts_query(query)
        if not safe_q:
            return []
        with self._connect() as conn:
            if session_id:
                rows = conn.execute(
                    """
                    SELECT session_id, source, snippet(tool_archive_fts, 2, '[[', ']]', '...', 24) AS snippet
                    FROM tool_archive_fts
                    WHERE tool_archive_fts MATCH ? AND session_id = ?
                    LIMIT ?
                    """,
                    (safe_q, session_id, limit),
                ).fetchall()
            else:
                rows = conn.execute(
                    """
                    SELECT session_id, source, snippet(tool_archive_fts, 2, '[[', ']]', '...', 24) AS snippet
                    FROM tool_archive_fts
                    WHERE tool_archive_fts MATCH ?
                    LIMIT ?
                    """,
                    (safe_q, limit),
                ).fetchall()
            return [dict(r) for r in rows]

    def list_sessions(self) -> list[dict[str, Any]]:
        with self._connect() as conn:
            rows = conn.execute(
                """
                SELECT
                    session_id,
                    COUNT(*) AS turn_count,
                    MAX(total_tokens) AS peak_tokens,
                    SUM(tokens_saved) AS total_tokens_saved,
                    SUM(dollars_saved) AS total_dollars_saved,
                    SUM(estimated_cost_usd) AS total_cost_usd,
                    MAX(utilization_pct) AS peak_utilization_pct,
                    MAX(model) AS model,
                    MAX(created_at) AS last_seen
                FROM turns
                GROUP BY session_id
                ORDER BY last_seen DESC
                """
            ).fetchall()
            return [dict(r) for r in rows]

    def get_session_turns(self, session_id: str) -> list[dict[str, Any]]:
        with self._connect() as conn:
            rows = conn.execute(
                "SELECT * FROM turns WHERE session_id = ? ORDER BY id ASC",
                (session_id,),
            ).fetchall()
            result = []
            for r in rows:
                d = dict(r)
                d["buckets"] = json.loads(d.pop("buckets_json"))
                d["segments"] = json.loads(d.pop("segments_json"))
                d["alerts"] = json.loads(d.pop("alerts_json"))
                result.append(d)
            return result

    def clear_session(self, session_id: str) -> None:
        with self._connect() as conn:
            conn.execute("DELETE FROM turns WHERE session_id = ?", (session_id,))
            conn.execute("DELETE FROM tool_archive_fts WHERE session_id = ?", (session_id,))
