"""SQLite-backed history for finished downloads.

Active jobs stay in memory (backend/jobs.py); the moment one reaches a
terminal state it is written here, so a restart of the app (or the PC)
keeps the library. The database is a single table with the fields the
frontend needs to re-render a card: title, uploader, thumbnail, files.
"""

from __future__ import annotations

import json
import sqlite3
import threading
import time
from pathlib import Path
from typing import Any

from . import config

_SCHEMA = """
CREATE TABLE IF NOT EXISTS jobs (
    id TEXT PRIMARY KEY,
    url TEXT NOT NULL,
    platform TEXT NOT NULL,
    format TEXT NOT NULL,
    title TEXT,
    uploader TEXT,
    thumbnail TEXT,
    duration REAL,
    files TEXT NOT NULL DEFAULT '[]',
    status TEXT NOT NULL,
    created_at REAL NOT NULL
)
"""

_write_lock = threading.Lock()


def _connect() -> sqlite3.Connection:
    db = config.JOBS_DB
    db.parent.mkdir(parents=True, exist_ok=True)
    conn = sqlite3.connect(db, timeout=10)
    conn.row_factory = sqlite3.Row
    # per-connection: the schema follows whatever JOBS_DB points at now
    conn.executescript(_SCHEMA)
    return conn


def job_to_record(job: Any) -> dict[str, Any]:
    """The flat row for a finished Job."""
    return {
        "id": job.id,
        "url": job.url,
        "platform": job.platform,
        "format": job.format,
        "title": job.title,
        "uploader": job.uploader,
        "thumbnail": job.thumbnail,
        "duration": job.duration,
        "files": [
            {key: item[key] for key in ("index", "name", "path", "size", "mode", "width", "height")}
            for item in (job.files or [])
        ],
        "status": job.status,
        "created_at": job.created_at,
    }


def save_job(record: dict[str, Any]) -> None:
    with _write_lock, _connect() as conn:
        conn.execute(
            """
            INSERT INTO jobs (id, url, platform, format, title, uploader, thumbnail,
                              duration, files, status, created_at)
            VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
            ON CONFLICT(id) DO UPDATE SET
                title=excluded.title, uploader=excluded.uploader,
                thumbnail=excluded.thumbnail, duration=excluded.duration,
                files=excluded.files, status=excluded.status
            """,
            (
                record["id"], record["url"], record["platform"], record["format"],
                record.get("title"), record.get("uploader"), record.get("thumbnail"),
                record.get("duration"), json.dumps(record.get("files") or []),
                record["status"], record["created_at"],
            ),
        )


def delete_job(job_id: str) -> None:
    with _write_lock, _connect() as conn:
        conn.execute("DELETE FROM jobs WHERE id = ?", (job_id,))


def load_jobs(platform: str | None = None, q: str | None = None, limit: int = 200) -> list[dict[str, Any]]:
    """Finished jobs, newest first, optionally filtered."""
    clauses: list[str] = ["1=1"]
    params: list[Any] = []
    if platform:
        clauses.append("platform = ?")
        params.append(platform)
    if q:
        # LIKE with escaped wildcards; match title, uploader or url
        needle = q.replace("\\", "\\\\").replace("%", r"\%").replace("_", r"\_")
        clauses.append("(title LIKE ? ESCAPE '\\' OR uploader LIKE ? ESCAPE '\\' OR url LIKE ? ESCAPE '\\')")
        like = f"%{needle}%"
        params.extend([like, like, like])
    params.append(limit)
    sql = f"SELECT * FROM jobs WHERE {' AND '.join(clauses)} ORDER BY created_at DESC, id LIMIT ?"
    with _connect() as conn:
        rows = conn.execute(sql, params).fetchall()
    out = []
    for row in rows:
        record = dict(row)
        record["files"] = json.loads(record["files"] or "[]")
        out.append(record)
    return out


def prune(keep: int = 200) -> int:
    """Keep only the newest `keep` rows; returns how many were removed."""
    with _write_lock, _connect() as conn:
        ids = [r["id"] for r in conn.execute(
            "SELECT id FROM jobs ORDER BY created_at DESC, id"
        ).fetchall()]
    stale = ids[keep:]
    for job_id in stale:
        delete_job(job_id)
    return len(stale)


def record_to_job(record: dict[str, Any]) -> Any:
    """Rebuild a browsable (non-runnable, archived) Job from a stored row."""
    from .jobs import Job

    job = Job(record["url"])
    job.id = record["id"]
    job.platform = record["platform"]
    job.format = record["format"]
    job.status = record["status"]
    job.stage = "Ready" if record["status"] == "ready" else "Failed"
    job.title = record.get("title")
    job.uploader = record.get("uploader")
    job.thumbnail = record.get("thumbnail")
    job.duration = record.get("duration")
    job.files = list(record.get("files") or [])
    job.created_at = record.get("created_at") or time.time()
    job._archived = True
    job.progress = 1.0 if record["status"] == "ready" else 0.0
    return job
