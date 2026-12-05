"""SQLite-backed persistence for completed jobs.

Keeps the job list (and their output file paths) across server restarts so a
VPS reboot doesn't wipe the user's download history. Active jobs are still run
in memory; only finished jobs are persisted.
"""

from __future__ import annotations

import json
import sqlite3
import threading
from typing import Any

from . import config

_lock = threading.Lock()


def _connect() -> sqlite3.Connection:
    config.DATA_DIR.mkdir(parents=True, exist_ok=True)
    conn = sqlite3.connect(str(config.JOBS_DB), timeout=10)
    conn.execute(
        "CREATE TABLE IF NOT EXISTS jobs ("
        "id TEXT PRIMARY KEY, url TEXT NOT NULL, status TEXT NOT NULL, "
        "data TEXT NOT NULL, created_at REAL NOT NULL)"
    )
    conn.commit()
    return conn


def save_job(record: dict[str, Any]) -> None:
    """Upsert a finished job record (must include 'id')."""
    payload = json.dumps(record, ensure_ascii=False)
    with _lock:
        conn = _connect()
        try:
            conn.execute(
                "INSERT INTO jobs (id, url, status, data, created_at) VALUES (?,?,?,?,?) "
                "ON CONFLICT(id) DO UPDATE SET url=excluded.url, status=excluded.status, "
                "data=excluded.data, created_at=excluded.created_at",
                (
                    record["id"],
                    record.get("url", ""),
                    record.get("status", ""),
                    payload,
                    float(record.get("created_at", 0.0)),
                ),
            )
            conn.commit()
        finally:
            conn.close()


def load_jobs() -> list[dict[str, Any]]:
    with _lock:
        conn = _connect()
        try:
            rows = conn.execute("SELECT data FROM jobs ORDER BY created_at DESC").fetchall()
        finally:
            conn.close()
    out: list[dict[str, Any]] = []
    for (data,) in rows:
        try:
            out.append(json.loads(data))
        except (ValueError, TypeError):
            continue
    return out


def delete_job(job_id: str) -> None:
    with _lock:
        conn = _connect()
        try:
            conn.execute("DELETE FROM jobs WHERE id = ?", (job_id,))
            conn.commit()
        finally:
            conn.close()


def job_to_record(job: Any) -> dict[str, Any]:
    """Serialise a Job (including file paths) for storage."""
    return {
        "id": job.id,
        "url": job.url,
        "platform": job.platform,
        "format": job.format,
        "status": job.status,
        "stage": job.stage,
        "progress": job.progress,
        "title": job.title,
        "uploader": job.uploader,
        "thumbnail": job.thumbnail,
        "duration": job.duration,
        "error": job.error,
        "hint": job.hint,
        "files": list(job.files),
        "created_at": job.created_at,
    }


def record_to_job(record: dict[str, Any]) -> Any:
    """Rebuild a read-only Job-like object from a stored record."""
    from .jobs import Job

    job = Job(record["url"], job_id=record["id"], format=record.get("format", "mp4"))
    job.platform = record.get("platform", job.platform)
    job.status = record.get("status", "ready")
    job.stage = record.get("stage", "")
    job.progress = float(record.get("progress", 0.0))
    job.title = record.get("title")
    job.uploader = record.get("uploader")
    job.thumbnail = record.get("thumbnail")
    job.duration = record.get("duration")
    job.error = record.get("error")
    job.hint = record.get("hint")
    job.files = list(record.get("files") or [])
    job.created_at = float(record.get("created_at", job.created_at))
    job._archived = True
    return job