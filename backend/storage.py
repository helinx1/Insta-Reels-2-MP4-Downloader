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
from typing import Any

from . import config

_write_lock = threading.Lock()

_LEGACY_SCHEMA = """
CREATE TABLE IF NOT EXISTS jobs (
    id TEXT PRIMARY KEY,
    url TEXT NOT NULL,
    status TEXT NOT NULL,
    data TEXT NOT NULL,
    created_at REAL NOT NULL
)
"""

# Columns a jobs row needs for the flat history queries. Older databases
# (pre-flat-schema) hold a JSON blob in `data` instead; those rows are merged
# in by load_jobs() and rewritten flat the next time they are saved.
_FLAT_COLUMNS = {
    "platform": "TEXT NOT NULL DEFAULT ''",
    "format": "TEXT NOT NULL DEFAULT 'mp4'",
    "title": "TEXT",
    "uploader": "TEXT",
    "thumbnail": "TEXT",
    "duration": "REAL",
    "files": "TEXT NOT NULL DEFAULT '[]'",
}


def _columns(conn: sqlite3.Connection) -> set[str]:
    return {row["name"] for row in conn.execute("PRAGMA table_info(jobs)").fetchall()}


def _ensure_schema(conn: sqlite3.Connection) -> None:
    conn.executescript(_LEGACY_SCHEMA)
    existing = _columns(conn)
    for name, shape in _FLAT_COLUMNS.items():
        if name not in existing:
            conn.execute(f"ALTER TABLE jobs ADD COLUMN {name} {shape}")
    conn.commit()


def _connect() -> sqlite3.Connection:
    db = config.JOBS_DB
    db.parent.mkdir(parents=True, exist_ok=True)
    conn = sqlite3.connect(db, timeout=10)
    conn.row_factory = sqlite3.Row
    # per-connection: the schema follows whatever JOBS_DB points at now
    _ensure_schema(conn)
    return conn


def job_to_record(job: Any) -> dict[str, Any]:
    """The flat row for a finished Job (plus the fields the card needs)."""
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
        "stage": job.stage,
        "progress": job.progress,
        "error": job.error,
        "hint": job.hint,
        "created_at": job.created_at,
    }


def save_job(record: dict[str, Any]) -> None:
    files = record.get("files") or []
    payload = json.dumps(
        {**record, "files": files},
        ensure_ascii=False,
        default=str,
    )
    with _write_lock, _connect() as conn:
        conn.execute(
            # shortcut: writes both flat columns and the legacy `data` blob for
            # on-disk databases created before the flat schema; remove the blob
            # column once all rows on-disk have been migrated.
            """
            INSERT INTO jobs (id, url, platform, format, title, uploader, thumbnail,
                              duration, files, status, created_at, data)
            VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
            ON CONFLICT(id) DO UPDATE SET
                url=excluded.url, platform=excluded.platform, format=excluded.format,
                title=excluded.title, uploader=excluded.uploader,
                thumbnail=excluded.thumbnail, duration=excluded.duration,
                files=excluded.files, status=excluded.status,
                created_at=excluded.created_at, data=excluded.data
            """,
            (
                record["id"], record["url"], record["platform"], record["format"],
                record.get("title"), record.get("uploader"), record.get("thumbnail"),
                record.get("duration"), json.dumps(files),
                record["status"], record["created_at"], payload,
            ),
        )


def delete_job(job_id: str) -> int:
    with _write_lock, _connect() as conn:
        return conn.execute("DELETE FROM jobs WHERE id = ?", (job_id,)).rowcount


def load_jobs(platform: str | None = None, q: str | None = None, limit: int = 200) -> list[dict[str, Any]]:
    """Finished jobs, newest first, optionally filtered."""
    clauses: list[str] = ["1=1"]
    params: list[Any] = []
    if platform:
        clauses.append("(platform = ? OR (platform = '' AND url LIKE ?))")
        params.append(platform)
        params.append("%youtube.com%" if platform == "youtube" else "%instagram.com%")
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
        record = _row_to_record(row)
        if record is None:
            continue
        if platform and _platform_of(record) != platform:
            continue
        if q and not _matches(record, q):
            continue
        out.append(record)
        if len(out) >= limit:
            break
    return out


def _row_to_record(row: sqlite3.Row) -> dict[str, Any] | None:
    """One row -> the flat record the frontend renders.

    Rows written by the pre-flat schema carry their payload in a JSON `data`
    blob; the empty flat columns fall back to it.
    """
    record = dict(row)
    payload: dict[str, Any] = {}
    raw = record.pop("data", None)
    if raw:
        try:
            parsed = json.loads(raw)
            if isinstance(parsed, dict):
                payload = parsed
        except (ValueError, TypeError):
            payload = {}
    for key in ("platform", "format", "title", "uploader", "thumbnail", "duration"):
        if not record.get(key) and payload.get(key) is not None:
            record[key] = payload[key]
    if not record.get("platform"):
        record["platform"] = _platform_of(record)
    files_raw = record.get("files")
    if isinstance(files_raw, str):
        try:
            record["files"] = json.loads(files_raw or "[]")
        except (ValueError, TypeError):
            record["files"] = []
    if not record.get("files") and payload.get("files"):
        record["files"] = payload["files"]
    record.setdefault("files", [])
    for key in ("stage", "progress", "error", "hint"):
        if record.get(key) is None and payload.get(key) is not None:
            record[key] = payload[key]
    if not record.get("id"):
        return None
    return record


def _matches(record: dict[str, Any], q: str) -> bool:
    needle = q.lower()
    haystack = " ".join(
        str(record.get(key) or "") for key in ("title", "uploader", "url")
    ).lower()
    return needle in haystack


def _platform_of(record: dict[str, Any]) -> str:
    if record.get("platform"):
        return str(record["platform"])
    from .extractor import platform_of

    return platform_of(record.get("url") or "")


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
    job.platform = record.get("platform") or job.platform
    job.format = record.get("format") or "mp4"
    job.status = record["status"]
    job.stage = record.get("stage") or ("Ready" if record["status"] == "ready" else "Failed")
    job.progress = float(record.get("progress", 1.0 if record["status"] == "ready" else 0.0))
    job.title = record.get("title")
    job.uploader = record.get("uploader")
    job.thumbnail = record.get("thumbnail")
    job.duration = record.get("duration")
    job.error = record.get("error")
    job.hint = record.get("hint")
    job.files = list(record.get("files") or [])
    job.created_at = record.get("created_at") or time.time()
    job._archived = True
    return job
