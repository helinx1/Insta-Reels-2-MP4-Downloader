"""Serverless history endpoints: KV-backed reads and the download write path."""

from __future__ import annotations

from pathlib import Path
from types import SimpleNamespace
from typing import ClassVar

import pytest
from fastapi import HTTPException

from backend import kvstore, ratelimit, serverless


class _RecordingJob:
    instances: ClassVar[list[_RecordingJob]] = []

    def __init__(self, url: str, format: str = "mp4") -> None:
        self.id = "directjob"
        self.url = url
        self.format = format
        self.platform = "youtube"
        self.status = "queued"
        self.title = "A clip"
        self.files: list[dict] = []
        self.error = None
        self.hint = None
        _RecordingJob.instances.append(self)

    def run(self, _settings: dict) -> None:
        target = Path(serverless.config.DOWNLOADS_DIR) / "direct.mp4"
        target.write_bytes(b"bytes")
        self.files = [{"index": 0, "name": target.name, "path": str(target)}]
        self.status = "ready"

    def to_dict(self) -> dict:
        return {
            "id": self.id, "url": self.url, "platform": self.platform,
            "format": self.format, "title": self.title, "status": self.status,
        }


def _patch_serverless(monkeypatch, tmp_path: Path) -> None:
    _RecordingJob.instances.clear()
    monkeypatch.setattr(serverless, "_limiter", ratelimit.SlidingWindow(1000))
    monkeypatch.setattr(serverless, "Job", _RecordingJob)
    monkeypatch.setattr(serverless, "_tools_ready", lambda: True)
    monkeypatch.setattr(serverless.config, "DOWNLOADS_DIR", tmp_path)


def _request():
    return SimpleNamespace(headers={}, client=SimpleNamespace(host="203.0.113.7"))


def test_history_empty_when_unconfigured(monkeypatch):
    monkeypatch.setattr(kvstore, "load_history", lambda **_: [])
    result = serverless.list_history()
    assert result == {"count": 0, "history": []}


def test_history_returns_saved_rows(monkeypatch):
    rows = [{"id": "job1", "title": "Clip", "platform": "youtube"}]
    monkeypatch.setattr(kvstore, "load_history", lambda **_: rows)
    result = serverless.list_history()
    assert result["count"] == 1
    assert result["history"][0]["id"] == "job1"


def test_history_degrades_to_empty_on_kv_error(monkeypatch):
    def boom(**_):
        raise kvstore.KVError("down")
    monkeypatch.setattr(kvstore, "load_history", boom)
    assert serverless.list_history() == {"count": 0, "history": []}


def test_delete_history_removes_row(monkeypatch):
    monkeypatch.setattr(kvstore, "delete_history", lambda _id: 1)
    assert serverless.delete_history_row("job1") == {"deleted": "job1"}


def test_delete_unknown_history_404s(monkeypatch):
    monkeypatch.setattr(kvstore, "delete_history", lambda _id: 0)
    with pytest.raises(HTTPException) as caught:
        serverless.delete_history_row("nope")
    assert caught.value.status_code == 404


def test_download_succeeds_when_history_write_fails(monkeypatch, tmp_path: Path):
    _patch_serverless(monkeypatch, tmp_path)

    def boom(_record):
        raise kvstore.KVError("down")
    monkeypatch.setattr(kvstore, "save_history", boom)

    response = serverless.download(serverless.UrlIn(url="https://youtu.be/dQw4w9WgXcQ"), _request())
    assert response.media_type == "video/mp4"


def test_successful_download_writes_history(monkeypatch, tmp_path: Path):
    _patch_serverless(monkeypatch, tmp_path)
    saved: list[dict] = []
    monkeypatch.setattr(kvstore, "save_history", lambda record: saved.append(record))

    serverless.download(serverless.UrlIn(url="https://youtu.be/dQw4w9WgXcQ"), _request())

    assert len(saved) == 1
    assert saved[0]["id"] == "directjob"
    assert saved[0]["status"] == "ready"
    assert saved[0]["title"] == "A clip"
    assert saved[0]["format"] == "mp4"
