"""Tests for the history API endpoints (GET /api/history, retry)."""

from __future__ import annotations

from pathlib import Path
from types import SimpleNamespace

import pytest

from backend import config, main, storage


@pytest.fixture()
def history_db(tmp_path: Path, monkeypatch) -> Path:
    db = tmp_path / "jobs.db"
    monkeypatch.setattr(config, "JOBS_DB", db)
    yield db


def _record(job_id: str, url: str, title: str, platform: str = "youtube") -> dict:
    return {
        "id": job_id, "url": url, "platform": platform, "format": "mp4",
        "title": title, "uploader": "up", "thumbnail": None, "duration": 10.0,
        "files": [{"index": 0, "name": "a.mp4", "path": "C:/x/a.mp4",
                   "size": 1, "mode": "remux", "width": 1080, "height": 1920}],
        "status": "ready", "created_at": 1000.0,
    }


def test_history_returns_stored_jobs(history_db) -> None:
    storage.save_job(_record("job1", "https://www.youtube.com/watch?v=abc", "Clip"))
    result = main.list_history()
    assert result["count"] == 1
    assert result["history"][0]["title"] == "Clip"
    assert result["history"][0]["files"][0]["name"] == "a.mp4"


def test_history_passes_filters(history_db) -> None:
    storage.save_job(_record("job1", "https://www.youtube.com/watch?v=abc", "Cat"))
    storage.save_job(_record("job2", "https://www.instagram.com/reel/x/", "Dog", platform="instagram"))
    yt = main.list_history(platform="youtube")
    assert [h["id"] for h in yt["history"]] == ["job1"]
    dog = main.list_history(q="dog")
    assert [h["id"] for h in dog["history"]] == ["job2"]


def test_history_handles_empty_table(history_db) -> None:
    result = main.list_history()
    assert result == {"count": 0, "history": []}


def test_retry_creates_a_new_job_from_history(monkeypatch, history_db) -> None:
    storage.save_job(_record("job1", "https://www.youtube.com/watch?v=abc", "Clip"))
    created: dict = {}

    def fake_create(url: str, fmt: str = "mp4"):
        created["url"] = url
        created["format"] = fmt
        return SimpleNamespace(id="job2", to_dict=lambda: {"id": "job2", "url": url})

    monkeypatch.setattr(main.manager, "create", fake_create)
    result = main.retry_from_history("job1")
    assert created["url"] == "https://www.youtube.com/watch?v=abc"
    assert result["id"] == "job2"


def test_retry_unknown_history_row_404s(history_db) -> None:
    from fastapi import HTTPException

    with pytest.raises(HTTPException) as exc:
        main.retry_from_history("nope")
    assert exc.value.status_code == 404


def test_delete_history_removes_the_row(history_db) -> None:
    storage.save_job(_record("job1", "https://www.youtube.com/watch?v=abc", "Clip"))
    result = main.delete_history_row("job1")
    assert result == {"deleted": "job1"}
    assert storage.load_jobs() == []


def test_delete_unknown_history_row_404s(history_db) -> None:
    from fastapi import HTTPException

    with pytest.raises(HTTPException) as exc:
        main.delete_history_row("nope")
    assert exc.value.status_code == 404
