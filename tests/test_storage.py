"""Tests for the SQLite-backed download history (backend/storage.py)."""

from __future__ import annotations

import json
import sqlite3
import time
from pathlib import Path

import pytest

from backend import config, storage
from backend.jobs import Job


@pytest.fixture()
def history_db(tmp_path: Path, monkeypatch) -> Path:
    db = tmp_path / "jobs.db"
    monkeypatch.setattr(config, "JOBS_DB", db)
    yield db


def _finished_job(url: str, title: str, status: str = "ready") -> Job:
    job = Job(url)
    job.title = title
    job.uploader = "someone"
    job.thumbnail = "https://example.com/t.webp"
    job.duration = 42.0
    job.status = status
    job.stage = "Ready" if status == "ready" else "Failed"
    job.files = [{
        "index": 0, "name": "clip.mp4", "path": "C:/downloads/clip.mp4",
        "size": 12345, "mode": "remux", "width": 1080, "height": 1920,
    }]
    return job


def test_save_and_load_round_trip(history_db: Path) -> None:
    job = _finished_job("https://www.youtube.com/watch?v=abc", "My clip")
    record = storage.job_to_record(job)
    storage.save_job(record)

    loaded = storage.load_jobs()
    assert len(loaded) == 1
    assert loaded[0]["id"] == job.id
    assert loaded[0]["title"] == "My clip"
    assert loaded[0]["platform"] == "youtube"
    assert loaded[0]["files"][0]["path"] == "C:/downloads/clip.mp4"


def test_load_returns_newest_first(history_db: Path) -> None:
    older = _finished_job("https://www.youtube.com/watch?v=aaa", "Old")
    older.created_at = time.time() - 500
    storage.save_job(storage.job_to_record(older))
    newer = _finished_job("https://www.instagram.com/reel/bbb/", "New")
    storage.save_job(storage.job_to_record(newer))

    loaded = storage.load_jobs()
    assert [r["title"] for r in loaded] == ["New", "Old"]


def test_delete_removes_the_row(history_db: Path) -> None:
    job = _finished_job("https://www.youtube.com/watch?v=aaa", "Clip")
    storage.save_job(storage.job_to_record(job))
    storage.delete_job(job.id)
    assert storage.load_jobs() == []


def test_load_filters_by_platform_and_query(history_db: Path) -> None:
    yt = _finished_job("https://www.youtube.com/watch?v=aaa", "Cat video")
    ig = _finished_job("https://www.instagram.com/reel/bbb/", "Dog reel")
    storage.save_job(storage.job_to_record(yt))
    storage.save_job(storage.job_to_record(ig))

    only_yt = storage.load_jobs(platform="youtube")
    assert [r["id"] for r in only_yt] == [yt.id]

    only_dog = storage.load_jobs(q="dog")
    assert [r["id"] for r in only_dog] == [ig.id]


def test_save_is_idempotent_upsert(history_db: Path) -> None:
    job = _finished_job("https://www.youtube.com/watch?v=aaa", "Before")
    storage.save_job(storage.job_to_record(job))
    job.title = "After"
    storage.save_job(storage.job_to_record(job))
    loaded = storage.load_jobs()
    assert len(loaded) == 1
    assert loaded[0]["title"] == "After"


def test_prune_keeps_only_the_latest_rows(history_db: Path) -> None:
    for i in range(30):
        job = _finished_job(f"https://www.youtube.com/watch?v=v{i:011d}", f"Clip {i}")
        job.created_at = time.time() + i  # strictly increasing
        storage.save_job(storage.job_to_record(job))
    storage.prune(keep=10)
    loaded = storage.load_jobs()
    assert len(loaded) == 10
    # the newest ten survive
    assert loaded[0]["title"] == "Clip 29"
    assert loaded[-1]["title"] == "Clip 20"


def test_legacy_schema_rows_are_migrated(history_db: Path) -> None:
    """The on-disk jobs.db predates the flat schema: id/url/status/data.

    Rows from the old JSON-blob layout must be readable, and writes must not
    crash against that older table.
    """
    db = sqlite3.connect(history_db)
    db.execute(
        """
        CREATE TABLE jobs (
            id TEXT PRIMARY KEY,
            url TEXT NOT NULL,
            status TEXT NOT NULL,
            data TEXT NOT NULL,
            created_at REAL NOT NULL
        )
        """
    )
    legacy = {
        "id": "legacy1",
        "url": "https://www.youtube.com/watch?v=legacy12345"[0:54],
        "platform": "youtube",
        "format": "mp4",
        "status": "ready",
        "stage": "Ready",
        "progress": 1.0,
        "title": "Old clip",
        "uploader": "oldtimer",
        "thumbnail": None,
        "duration": 12.0,
        "error": None,
        "hint": None,
        "files": [{
            "index": 0, "name": "old.mp4", "path": "C:/downloads/old.mp4",
            "size": 99, "mode": "remux", "width": 720, "height": 1280,
        }],
        "created_at": 1000.0,
    }
    db.execute(
        "INSERT INTO jobs VALUES (?, ?, ?, ?, ?)",
        (legacy["id"], legacy["url"], "ready", json.dumps(legacy), 1000.0),
    )
    db.commit()
    db.close()

    loaded = storage.load_jobs()
    assert [r["id"] for r in loaded] == ["legacy1"]
    assert loaded[0]["title"] == "Old clip"
    assert loaded[0]["platform"] == "youtube"
    assert loaded[0]["files"][0]["name"] == "old.mp4"

    # a write against the migrated table still works
    newer = _finished_job("https://www.youtube.com/watch?v=abc", "New clip")
    storage.save_job(storage.job_to_record(newer))
    titles = [r["title"] for r in storage.load_jobs()]
    assert "New clip" in titles and "Old clip" in titles


def test_record_to_job_restores_a_browsable_job(history_db: Path) -> None:
    job = _finished_job("https://www.youtube.com/watch?v=abc", "My clip")
    record = storage.job_to_record(job)
    storage.save_job(record)

    restored = storage.record_to_job(storage.load_jobs()[0])
    assert restored.url == job.url
    assert restored.title == "My clip"
    assert restored.status == "ready"
    assert restored.files[0]["name"] == "clip.mp4"
    assert restored._archived is True
    # an archived job must never be picked up as runnable
    assert restored.cancel_event is not None
