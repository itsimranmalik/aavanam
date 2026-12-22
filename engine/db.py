"""SQLite database layer with FTS5 full-text search, staging, and undo logging."""

from __future__ import annotations

import json
import sqlite3
import warnings
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

CURRENT_SCHEMA_VERSION = 2


def _utc_now() -> str:
    return datetime.now(timezone.utc).isoformat()


def _connect_db(db_path: Path, passphrase: str | None = None) -> sqlite3.Connection:
    if passphrase:
        try:
            import sqlcipher3  # type: ignore[import-not-found]

            conn = sqlcipher3.connect(str(db_path), check_same_thread=False)
            conn.execute(f"PRAGMA key = '{passphrase.replace(chr(39), chr(39) * 2)}';")
            return conn
        except ImportError:
            warnings.warn(
                "sqlcipher3 is not installed; falling back to standard unencrypted SQLite.",
                RuntimeWarning,
                stacklevel=2,
            )
    return sqlite3.connect(str(db_path), check_same_thread=False)


class Database:
    """Manages Aavanam's local SQLite state, FTS5 index, migrations, and action history."""

    def __init__(self, db_path: Path | str, passphrase: str | None = None) -> None:
        self.db_path = Path(db_path)
        self.db_path.parent.mkdir(parents=True, exist_ok=True)
        self.conn = _connect_db(self.db_path, passphrase=passphrase)
        self.conn.row_factory = sqlite3.Row
        self.conn.execute("PRAGMA foreign_keys = ON;")
        self._init_schema()
        self._migrate_schema()

    def close(self) -> None:
        """Close the underlying SQLite connection."""
        self.conn.close()

    def __enter__(self) -> Database:
        return self

    def __exit__(self, exc_type: Any, exc_val: Any, exc_tb: Any) -> None:
        self.close()

    def _init_schema(self) -> None:
        with self.conn:
            self.conn.executescript(
                """
                CREATE TABLE IF NOT EXISTS files (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    path TEXT UNIQUE NOT NULL,
                    name TEXT NOT NULL,
                    extension TEXT NOT NULL DEFAULT '',
                    size INTEGER NOT NULL,
                    mtime REAL NOT NULL,
                    sha256 TEXT,
                    partial_hash TEXT,
                    file_type TEXT NOT NULL,
                    is_duplicate INTEGER NOT NULL DEFAULT 0,
                    duplicate_of INTEGER REFERENCES files(id) ON DELETE SET NULL,
                    scanned_at TEXT NOT NULL
                );

                CREATE TABLE IF NOT EXISTS metadata (
                    file_id INTEGER PRIMARY KEY REFERENCES files(id) ON DELETE CASCADE,
                    captured_at TEXT,
                    latitude REAL,
                    longitude REAL,
                    location TEXT,
                    category TEXT,
                    provider TEXT,
                    document_date TEXT,
                    confidence REAL,
                    extracted_text TEXT,
                    raw_json TEXT
                );

                CREATE TABLE IF NOT EXISTS staged_actions (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    file_id INTEGER REFERENCES files(id) ON DELETE CASCADE,
                    source_path TEXT NOT NULL,
                    dest_path TEXT NOT NULL,
                    action_type TEXT NOT NULL DEFAULT 'MOVE',
                    status TEXT NOT NULL DEFAULT 'PENDING_REVIEW',
                    reason TEXT,
                    created_at TEXT NOT NULL
                );

                CREATE TABLE IF NOT EXISTS action_log (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    batch_id TEXT NOT NULL,
                    file_id INTEGER,
                    source_path TEXT NOT NULL,
                    dest_path TEXT NOT NULL,
                    action_type TEXT NOT NULL,
                    sha256 TEXT,
                    executed_at TEXT NOT NULL,
                    undone INTEGER NOT NULL DEFAULT 0
                );

                CREATE VIRTUAL TABLE IF NOT EXISTS files_fts USING fts5(
                    file_id UNINDEXED,
                    path,
                    name,
                    location,
                    category,
                    provider,
                    document_date,
                    extracted_text
                );
                """
            )

    def _migrate_schema(self) -> None:
        """Automatically migrate v1.0 databases to v2.0 without data loss."""
        with self.conn:
            self.conn.executescript(
                """
                CREATE TABLE IF NOT EXISTS schema_version (
                    version INTEGER PRIMARY KEY,
                    applied_at TEXT NOT NULL
                );

                CREATE TABLE IF NOT EXISTS settings (
                    key TEXT PRIMARY KEY,
                    value TEXT NOT NULL,
                    updated_at TEXT NOT NULL
                );
                """
            )
            cols = {
                row["name"]
                for row in self.conn.execute("PRAGMA table_info(metadata)").fetchall()
            }
            for col_name, col_type in (
                ("cluster_id", "TEXT"),
                ("cluster_label", "TEXT"),
                ("schema_style", "TEXT"),
            ):
                if col_name not in cols:
                    self.conn.execute(f"ALTER TABLE metadata ADD COLUMN {col_name} {col_type}")

            self.conn.execute(
                "INSERT OR IGNORE INTO schema_version (version, applied_at) VALUES (?, ?)",
                (CURRENT_SCHEMA_VERSION, _utc_now()),
            )

    def get_schema_version(self) -> int:
        """Return the highest applied SQLite schema version."""
        row = self.conn.execute("SELECT MAX(version) AS v FROM schema_version").fetchone()
        return int(row["v"]) if row and row["v"] is not None else 1

    def get_setting(self, key: str, default: str | None = None) -> str | None:
        """Retrieve a persisted application setting."""
        row = self.conn.execute("SELECT value FROM settings WHERE key = ?", (key,)).fetchone()
        return str(row["value"]) if row else default

    def set_setting(self, key: str, value: str) -> None:
        """Persist an application setting."""
        with self.conn:
            self.conn.execute(
                """
                INSERT INTO settings (key, value, updated_at)
                VALUES (?, ?, ?)
                ON CONFLICT(key) DO UPDATE SET
                    value = excluded.value,
                    updated_at = excluded.updated_at
                """,
                (key, value, _utc_now()),
            )

    def get_timeline_items(self, limit: int = 200) -> list[dict[str, Any]]:
        """Return indexed files ordered chronologically for the Timeline view."""
        rows = self.conn.execute(
            """
            SELECT f.id, f.path, f.name, f.file_type, f.size,
                   COALESCE(m.captured_at, m.document_date, '') AS sort_date,
                   m.captured_at, m.document_date, m.location, m.category,
                   m.provider, m.confidence, m.cluster_id, m.cluster_label
            FROM files f
            LEFT JOIN metadata m ON m.file_id = f.id
            WHERE f.is_duplicate = 0
            ORDER BY sort_date DESC, f.id DESC
            LIMIT ?
            """,
            (limit,),
        ).fetchall()
        return [dict(r) for r in rows]

    def upsert_file(
        self,
        *,
        path: Path | str,
        name: str,
        extension: str,
        size: int,
        mtime: float,
        sha256: str | None,
        partial_hash: str | None,
        file_type: str,
        is_duplicate: bool = False,
        duplicate_of: int | None = None,
    ) -> int:
        """Insert or update a scanned file record and return its file_id."""
        path_str = str(Path(path))
        now = _utc_now()
        with self.conn:
            self.conn.execute(
                """
                INSERT INTO files (
                    path, name, extension, size, mtime, sha256, partial_hash,
                    file_type, is_duplicate, duplicate_of, scanned_at
                )
                VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                ON CONFLICT(path) DO UPDATE SET
                    name = excluded.name,
                    extension = excluded.extension,
                    size = excluded.size,
                    mtime = excluded.mtime,
                    sha256 = excluded.sha256,
                    partial_hash = excluded.partial_hash,
                    file_type = excluded.file_type,
                    is_duplicate = excluded.is_duplicate,
                    duplicate_of = excluded.duplicate_of,
                    scanned_at = excluded.scanned_at
                """,
                (
                    path_str,
                    name,
                    extension,
                    size,
                    mtime,
                    sha256,
                    partial_hash,
                    file_type,
                    int(is_duplicate),
                    duplicate_of,
                    now,
                ),
            )
            row = self.conn.execute("SELECT id FROM files WHERE path = ?", (path_str,)).fetchone()
            assert row is not None
            return int(row["id"])

    def upsert_metadata(
        self,
        *,
        file_id: int,
        captured_at: str | None = None,
        latitude: float | None = None,
        longitude: float | None = None,
        location: str | None = None,
        category: str | None = None,
        provider: str | None = None,
        document_date: str | None = None,
        confidence: float | None = None,
        extracted_text: str | None = None,
        raw_data: dict[str, Any] | None = None,
    ) -> None:
        """Insert or update extracted metadata and refresh the FTS5 index."""
        raw_json = json.dumps(raw_data, ensure_ascii=False) if raw_data is not None else None
        with self.conn:
            self.conn.execute(
                """
                INSERT INTO metadata (
                    file_id, captured_at, latitude, longitude, location,
                    category, provider, document_date, confidence, extracted_text, raw_json
                )
                VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                ON CONFLICT(file_id) DO UPDATE SET
                    captured_at = excluded.captured_at,
                    latitude = excluded.latitude,
                    longitude = excluded.longitude,
                    location = excluded.location,
                    category = excluded.category,
                    provider = excluded.provider,
                    document_date = excluded.document_date,
                    confidence = excluded.confidence,
                    extracted_text = excluded.extracted_text,
                    raw_json = excluded.raw_json
                """,
                (
                    file_id,
                    captured_at,
                    latitude,
                    longitude,
                    location,
                    category,
                    provider,
                    document_date,
                    confidence,
                    extracted_text,
                    raw_json,
                ),
            )
            self._refresh_fts(file_id)

    def _refresh_fts(self, file_id: int) -> None:
        row = self.conn.execute(
            """
            SELECT f.id AS file_id, f.path, f.name,
                   COALESCE(m.location, '') AS location,
                   COALESCE(m.category, '') AS category,
                   COALESCE(m.provider, '') AS provider,
                   COALESCE(m.document_date, '') AS document_date,
                   COALESCE(m.extracted_text, '') AS extracted_text
            FROM files f
            LEFT JOIN metadata m ON m.file_id = f.id
            WHERE f.id = ?
            """,
            (file_id,),
        ).fetchone()
        self.conn.execute("DELETE FROM files_fts WHERE file_id = ?", (file_id,))
        if row is not None:
            self.conn.execute(
                """
                INSERT INTO files_fts (
                    file_id, path, name, location, category, provider, document_date, extracted_text
                )
                VALUES (?, ?, ?, ?, ?, ?, ?, ?)
                """,
                (
                    row["file_id"],
                    row["path"],
                    row["name"],
                    row["location"],
                    row["category"],
                    row["provider"],
                    row["document_date"],
                    row["extracted_text"],
                ),
            )

    def clear_pending_actions(self) -> None:
        """Remove all unapplied PENDING_REVIEW staged actions."""
        with self.conn:
            self.conn.execute("DELETE FROM staged_actions WHERE status = 'PENDING_REVIEW'")

    def stage_action(
        self,
        *,
        file_id: int,
        source_path: Path | str,
        dest_path: Path | str,
        action_type: str = "MOVE",
        status: str = "PENDING_REVIEW",
        reason: str | None = None,
    ) -> int:
        """Stage a proposed file action for review."""
        with self.conn:
            cur = self.conn.execute(
                """
                INSERT INTO staged_actions (
                    file_id, source_path, dest_path, action_type, status, reason, created_at
                )
                VALUES (?, ?, ?, ?, ?, ?, ?)
                """,
                (file_id, str(Path(source_path)), str(Path(dest_path)), action_type, status, reason, _utc_now()),
            )
            assert cur.lastrowid is not None
            return int(cur.lastrowid)

    def get_staged_actions(self, status: str | None = "PENDING_REVIEW") -> list[dict[str, Any]]:
        """Return staged actions joined with file and metadata details."""
        query = """
            SELECT sa.id, sa.file_id, sa.source_path, sa.dest_path, sa.action_type,
                   sa.status, sa.reason, sa.created_at,
                   f.file_type, f.size, f.sha256, f.is_duplicate,
                   m.captured_at, m.location, m.category, m.provider,
                   m.document_date, m.confidence
            FROM staged_actions sa
            LEFT JOIN files f ON f.id = sa.file_id
            LEFT JOIN metadata m ON m.file_id = sa.file_id
        """
        params: tuple[Any, ...] = ()
        if status is not None:
            query += " WHERE sa.status = ?"
            params = (status,)
        query += " ORDER BY sa.id ASC"
        rows = self.conn.execute(query, params).fetchall()
        return [dict(r) for r in rows]

    def update_staged_status(self, action_id: int, status: str) -> None:
        """Update the status of a staged action."""
        with self.conn:
            self.conn.execute("UPDATE staged_actions SET status = ? WHERE id = ?", (status, action_id))

    def log_action(
        self,
        *,
        batch_id: str,
        file_id: int | None,
        source_path: Path | str,
        dest_path: Path | str,
        action_type: str,
        sha256: str | None,
    ) -> int:
        """Record an executed file operation in action_log for undo support."""
        with self.conn:
            cur = self.conn.execute(
                """
                INSERT INTO action_log (
                    batch_id, file_id, source_path, dest_path, action_type, sha256, executed_at, undone
                )
                VALUES (?, ?, ?, ?, ?, ?, ?, 0)
                """,
                (batch_id, file_id, str(Path(source_path)), str(Path(dest_path)), action_type, sha256, _utc_now()),
            )
            assert cur.lastrowid is not None
            return int(cur.lastrowid)

    def get_last_active_batch_id(self) -> str | None:
        """Return the most recent batch_id that has not yet been undone."""
        row = self.conn.execute(
            """
            SELECT batch_id FROM action_log
            WHERE undone = 0
            ORDER BY id DESC
            LIMIT 1
            """
        ).fetchone()
        return str(row["batch_id"]) if row else None

    def get_batch_actions(self, batch_id: str, include_undone: bool = False) -> list[dict[str, Any]]:
        """Return all logged actions for a given batch_id."""
        query = "SELECT * FROM action_log WHERE batch_id = ?"
        if not include_undone:
            query += " AND undone = 0"
        query += " ORDER BY id DESC"
        rows = self.conn.execute(query, (batch_id,)).fetchall()
        return [dict(r) for r in rows]

    def mark_batch_undone(self, batch_id: str) -> None:
        """Mark all actions in a batch as undone."""
        with self.conn:
            self.conn.execute("UPDATE action_log SET undone = 1 WHERE batch_id = ?", (batch_id,))

    def update_file_path(self, file_id: int, new_path: Path | str) -> None:
        """Update a file's stored path and name after an apply or undo move."""
        p = Path(new_path)
        with self.conn:
            self.conn.execute(
                "UPDATE files SET path = ?, name = ? WHERE id = ?",
                (str(p), p.name, file_id),
            )
            self._refresh_fts(file_id)

    def get_file_by_sha256(self, sha256: str) -> dict[str, Any] | None:
        """Find the first non-duplicate file matching the given SHA-256."""
        row = self.conn.execute(
            "SELECT * FROM files WHERE sha256 = ? AND is_duplicate = 0 ORDER BY id ASC LIMIT 1",
            (sha256,),
        ).fetchone()
        return dict(row) if row else None

    def get_all_files(self) -> list[dict[str, Any]]:
        """Return all files joined with metadata."""
        rows = self.conn.execute(
            """
            SELECT f.*, m.captured_at, m.latitude, m.longitude, m.location,
                   m.category, m.provider, m.document_date, m.confidence, m.extracted_text
            FROM files f
            LEFT JOIN metadata m ON m.file_id = f.id
            ORDER BY f.id ASC
            """
        ).fetchall()
        return [dict(r) for r in rows]

    def search(self, query: str, limit: int = 50) -> list[dict[str, Any]]:
        """Search indexed files and metadata using SQLite FTS5."""
        cleaned = query.strip()
        if not cleaned:
            return self.get_all_files()[:limit]

        # Escape double quotes for safe FTS5 MATCH query
        tokens = [f'"{tok.replace(chr(34), "")}"*' for tok in cleaned.split() if tok]
        fts_query = " AND ".join(tokens) if tokens else '""'

        rows = self.conn.execute(
            """
            SELECT f.*, m.captured_at, m.latitude, m.longitude, m.location,
                   m.category, m.provider, m.document_date, m.confidence, m.extracted_text
            FROM files_fts fts
            JOIN files f ON f.id = fts.file_id
            LEFT JOIN metadata m ON m.file_id = f.id
            WHERE files_fts MATCH ?
            ORDER BY rank
            LIMIT ?
            """,
            (fts_query, limit),
        ).fetchall()
        return [dict(r) for r in rows]

    def get_stats(self) -> dict[str, Any]:
        """Return summary statistics for UI/CLI status display."""
        total_files = self.conn.execute("SELECT COUNT(*) FROM files").fetchone()[0]
        duplicates = self.conn.execute("SELECT COUNT(*) FROM files WHERE is_duplicate = 1").fetchone()[0]
        pending = self.conn.execute(
            "SELECT COUNT(*) FROM staged_actions WHERE status = 'PENDING_REVIEW'"
        ).fetchone()[0]
        applied_batches = self.conn.execute(
            "SELECT COUNT(DISTINCT batch_id) FROM action_log WHERE undone = 0"
        ).fetchone()[0]
        return {
            "total_files": total_files,
            "duplicates": duplicates,
            "pending_actions": pending,
            "active_batches": applied_batches,
        }
