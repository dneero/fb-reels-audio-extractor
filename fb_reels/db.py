"""SQLite download history."""

from __future__ import annotations

import sqlite3
import threading
from contextlib import contextmanager
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Iterable

from . import config

SCHEMA = """
CREATE TABLE IF NOT EXISTS downloads (
    id          INTEGER PRIMARY KEY AUTOINCREMENT,
    reel_id     TEXT NOT NULL,
    url         TEXT NOT NULL,
    author      TEXT DEFAULT '',
    caption     TEXT DEFAULT '',
    filename    TEXT DEFAULT '',
    file_path   TEXT DEFAULT '',
    bitrate     INTEGER DEFAULT 0,
    duration    REAL DEFAULT 0,
    filesize    INTEGER DEFAULT 0,
    transcript  TEXT DEFAULT '',
    status      TEXT NOT NULL DEFAULT 'done',
    error       TEXT DEFAULT '',
    created_at  TEXT NOT NULL,
    updated_at  TEXT NOT NULL
);
CREATE UNIQUE INDEX IF NOT EXISTS idx_downloads_reel_bitrate
    ON downloads(reel_id, bitrate);
CREATE INDEX IF NOT EXISTS idx_downloads_status ON downloads(status);
CREATE INDEX IF NOT EXISTS idx_downloads_updated ON downloads(updated_at);
"""

COLUMNS = (
    "id",
    "reel_id",
    "url",
    "author",
    "caption",
    "filename",
    "file_path",
    "bitrate",
    "duration",
    "filesize",
    "transcript",
    "status",
    "error",
    "created_at",
    "updated_at",
)


def _now() -> str:
    return datetime.now(timezone.utc).astimezone().strftime("%Y-%m-%d %H:%M:%S")


class HistoryDB:
    """Single-connection, lock-protected SQLite wrapper (shared by worker threads)."""

    def __init__(self, path: Path | None = None) -> None:
        self.path = Path(path or config.DB_PATH)
        self.path.parent.mkdir(parents=True, exist_ok=True)
        self._lock = threading.RLock()
        self._conn = sqlite3.connect(str(self.path), check_same_thread=False)
        self._conn.row_factory = sqlite3.Row
        with self._lock:
            self._conn.executescript(SCHEMA)
            self._conn.commit()

    # ---------------------------------------------------------------- internals

    @contextmanager
    def _cursor(self):
        with self._lock:
            cur = self._conn.cursor()
            try:
                yield cur
                self._conn.commit()
            finally:
                cur.close()

    # ------------------------------------------------------------------- writes

    def record(
        self,
        *,
        reel_id: str,
        url: str,
        author: str = "",
        caption: str = "",
        filename: str = "",
        file_path: str = "",
        bitrate: int = 0,
        duration: float = 0.0,
        filesize: int = 0,
        transcript: str = "",
        status: str = "done",
        error: str = "",
    ) -> None:
        stamp = _now()
        with self._cursor() as cur:
            cur.execute(
                """
                INSERT INTO downloads (reel_id, url, author, caption, filename, file_path,
                                       bitrate, duration, filesize, transcript, status, error,
                                       created_at, updated_at)
                VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                ON CONFLICT(reel_id, bitrate) DO UPDATE SET
                    url=excluded.url,
                    author=excluded.author,
                    caption=excluded.caption,
                    filename=excluded.filename,
                    file_path=excluded.file_path,
                    duration=excluded.duration,
                    filesize=excluded.filesize,
                    transcript=excluded.transcript,
                    status=excluded.status,
                    error=excluded.error,
                    updated_at=excluded.updated_at
                """,
                (
                    str(reel_id),
                    url,
                    author or "",
                    caption or "",
                    filename or "",
                    file_path or "",
                    int(bitrate or 0),
                    float(duration or 0),
                    int(filesize or 0),
                    transcript or "",
                    status,
                    error or "",
                    stamp,
                    stamp,
                ),
            )

    def delete(self, row_id: int) -> None:
        with self._cursor() as cur:
            cur.execute("DELETE FROM downloads WHERE id = ?", (int(row_id),))

    def delete_all(self) -> int:
        with self._cursor() as cur:
            cur.execute("SELECT COUNT(*) FROM downloads")
            count = int(cur.fetchone()[0])
            cur.execute("DELETE FROM downloads")
            return count

    # -------------------------------------------------------------------- reads

    def completed_reel_ids(self) -> set[str]:
        with self._cursor() as cur:
            cur.execute("SELECT DISTINCT reel_id FROM downloads WHERE status = 'done'")
            return {row[0] for row in cur.fetchall()}

    def completed_bitrates(self, reel_id: str) -> set[int]:
        with self._cursor() as cur:
            cur.execute(
                "SELECT bitrate FROM downloads WHERE status = 'done' AND reel_id = ?", (str(reel_id),)
            )
            return {int(row[0]) for row in cur.fetchall()}

    def rows(
        self,
        *,
        limit: int = 1000,
        status: str | None = None,
        search: str | None = None,
    ) -> list[dict[str, Any]]:
        sql = f"SELECT {', '.join(COLUMNS)} FROM downloads"
        clauses: list[str] = []
        params: list[Any] = []
        if status and status != "all":
            clauses.append("status = ?")
            params.append(status)
        if search:
            clauses.append("(caption LIKE ? OR author LIKE ? OR filename LIKE ? OR transcript LIKE ?)")
            needle = f"%{search}%"
            params.extend([needle, needle, needle, needle])
        if clauses:
            sql += " WHERE " + " AND ".join(clauses)
        sql += " ORDER BY id DESC LIMIT ?"
        params.append(int(limit))
        with self._cursor() as cur:
            cur.execute(sql, params)
            return [dict(row) for row in cur.fetchall()]

    def stats(self) -> dict[str, Any]:
        with self._cursor() as cur:
            cur.execute("SELECT COUNT(*), COALESCE(SUM(filesize), 0) FROM downloads WHERE status = 'done'")
            done, total_size = cur.fetchone()
            cur.execute("SELECT COUNT(*) FROM downloads WHERE status = 'failed'")
            failed = cur.fetchone()[0]
            return {"done": int(done), "failed": int(failed), "total_size": int(total_size)}

    def close(self) -> None:
        with self._lock:
            try:
                self._conn.close()
            except sqlite3.Error:
                pass


def export_csv(rows: Iterable[dict[str, Any]]) -> str:
    """Render history rows as CSV text (Excel-friendly column order)."""
    import csv
    import io

    fieldnames = [
        "reel_id",
        "url",
        "author",
        "caption",
        "filename",
        "file_path",
        "bitrate",
        "duration",
        "filesize",
        "status",
        "error",
        "transcript",
        "created_at",
    ]
    buffer = io.StringIO()
    writer = csv.DictWriter(buffer, fieldnames=fieldnames, extrasaction="ignore")
    writer.writeheader()
    for row in rows:
        writer.writerow({key: row.get(key, "") for key in fieldnames})
    return buffer.getvalue()
