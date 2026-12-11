"""History persistence for stateless hosts (Vercel KV / Upstash Redis).

The desktop app stores finished downloads in SQLite; a serverless host has no
persistent filesystem, so finished downloads are kept in one Redis list instead.
When the KV environment variables are absent the store is inert: reads return
nothing and writes are dropped, so a download never fails because of history.
"""

from __future__ import annotations

import json
import os
from typing import Any

from upstash_redis import Redis

KEY = "reel:history"
MAX_ROWS = 200
TTL_SECONDS = 365 * 24 * 3600


class KVError(RuntimeError):
    """A configured store that could not be reached."""


def configured() -> bool:
    return bool(_url() and _token())


def _url() -> str:
    return os.environ.get("KV_REST_API_URL") or os.environ.get("UPSTASH_REDIS_REST_URL", "")


def _token() -> str:
    return os.environ.get("KV_REST_API_TOKEN") or os.environ.get("UPSTASH_REDIS_REST_TOKEN", "")


def _redis() -> Redis:
    return Redis(url=_url(), token=_token())


def save_history(record: dict[str, Any]) -> None:
    """Prepend a finished download, keeping the newest MAX_ROWS entries."""
    if not configured():
        return
    try:
        client = _redis()
        client.lpush(KEY, json.dumps(record, default=str))
        client.ltrim(KEY, 0, MAX_ROWS - 1)
        client.expire(KEY, TTL_SECONDS)
    except Exception as exc:
        raise KVError(str(exc)) from exc


def load_history(
    platform: str | None = None, q: str | None = None, limit: int = MAX_ROWS
) -> list[dict[str, Any]]:
    """Finished downloads, newest first, optionally filtered."""
    if not configured():
        return []
    try:
        items = _redis().lrange(KEY, 0, -1) or []
    except Exception as exc:
        raise KVError(str(exc)) from exc

    rows: list[dict[str, Any]] = []
    needle = (q or "").strip().lower()
    for item in items:
        try:
            record = json.loads(item)
        except (TypeError, ValueError):
            continue
        if platform and record.get("platform") != platform:
            continue
        if needle:
            haystack = f"{record.get('title') or ''} {record.get('uploader') or ''}".lower()
            if needle not in haystack:
                continue
        rows.append(record)
        if len(rows) >= limit:
            break
    return rows


def delete_history(job_id: str) -> int:
    """Remove one entry by job id. Returns the number removed (0 or 1)."""
    if not configured():
        return 0
    try:
        client = _redis()
        items = client.lrange(KEY, 0, -1) or []
        for item in items:
            try:
                if json.loads(item).get("id") == job_id:
                    return int(client.lrem(KEY, 1, item))
            except (TypeError, ValueError, AttributeError):
                continue
        return 0
    except Exception as exc:
        raise KVError(str(exc)) from exc
