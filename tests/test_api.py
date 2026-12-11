"""Tests for the HTTP entry points: format pass-through and served media types."""

from __future__ import annotations

from pathlib import Path
from types import SimpleNamespace
from typing import ClassVar

import pytest
from fastapi import HTTPException
from fastapi.responses import FileResponse

from backend import downloader, main, ratelimit, serverless


class _FakeJob:
    def __init__(self, path: Path, name: str) -> None:
        self.files = [{"index": 0, "name": name, "path": str(path)}]

    def file_at(self, index: int) -> dict | None:
        return self.files[0] if index == 0 else None


def test_create_job_passes_format(monkeypatch):
    seen: dict = {}

    def fake_create(url: str, fmt: str):
        seen["url"] = url
        seen["format"] = fmt
        return SimpleNamespace(to_dict=lambda: {"format": fmt})

    monkeypatch.setattr(main.manager, "create", fake_create)
    payload = main.create_job(main.UrlIn(url="https://youtu.be/dQw4w9WgXcQ", format="mp3"))

    assert seen == {"url": "https://www.youtube.com/watch?v=dQw4w9WgXcQ", "format": "mp3"}
    assert payload["format"] == "mp3"


def test_create_job_defaults_to_mp4(monkeypatch):
    seen: dict = {}

    def fake_create(url: str, fmt: str):
        seen["format"] = fmt
        return SimpleNamespace(to_dict=lambda: {})

    monkeypatch.setattr(main.manager, "create", fake_create)
    main.create_job(main.UrlIn(url="https://youtu.be/dQw4w9WgXcQ"))

    assert seen["format"] == "mp4"


def test_get_file_serves_mp3_as_audio(monkeypatch, tmp_path: Path):
    path = tmp_path / "clip.mp3"
    path.write_bytes(b"ID3")
    monkeypatch.setattr(main.manager, "get", lambda _job_id: _FakeJob(path, "clip.mp3"))

    response = main.get_file("fake", 0)

    assert isinstance(response, FileResponse)
    assert response.media_type == "audio/mpeg"
    assert response.filename == "clip.mp3"


def test_get_file_serves_mp4_as_video(monkeypatch, tmp_path: Path):
    path = tmp_path / "clip.mp4"
    path.write_bytes(b"ftyp")
    monkeypatch.setattr(main.manager, "get", lambda _job_id: _FakeJob(path, "clip.mp4"))

    response = main.get_file("fake", 0)

    assert response.media_type == "video/mp4"


def test_create_job_rejects_unknown_host():
    with pytest.raises(HTTPException) as caught:
        main.create_job(main.UrlIn(url="https://example.com/not-a-video"))

    assert caught.value.status_code == 422


def test_health_reports_platforms_and_formats():
    payload = main.health()

    assert "youtube" in payload["platforms"]
    assert "mp3" in payload["formats"]
    assert "mp4" in payload["formats"]


class _RecordingJob:
    """Stands in for jobs.Job and writes the file the download would produce."""

    instances: ClassVar[list[_RecordingJob]] = []

    def __init__(self, url: str, format: str = "mp4") -> None:
        self.url = url
        self.format = format
        self.status = "queued"
        self.files: list[dict] = []
        self.error = None
        self.hint = None
        _RecordingJob.instances.append(self)

    def run(self, _settings: dict) -> None:
        suffix = ".mp3" if self.format == "mp3" else ".mp4"
        target = Path(serverless.config.DOWNLOADS_DIR) / f"direct{suffix}"
        target.write_bytes(b"bytes")
        self.files = [{"index": 0, "name": target.name, "path": str(target)}]
        self.status = "ready"

    def to_dict(self) -> dict:
        return {
            "id": "direct", "url": self.url, "platform": "youtube",
            "format": self.format, "status": self.status, "title": "Clip",
        }


def _patch_serverless(monkeypatch, tmp_path: Path) -> None:
    _RecordingJob.instances.clear()
    monkeypatch.setattr(serverless, "_limiter", ratelimit.SlidingWindow(1000))
    monkeypatch.setattr(serverless, "Job", _RecordingJob)
    monkeypatch.setattr(serverless, "_tools_ready", lambda: True)
    monkeypatch.setattr(serverless.config, "DOWNLOADS_DIR", tmp_path)


def _request(ip: str = "203.0.113.7", forwarded: str | None = None):
    """Stands in for a Starlette request: the limiter only reads headers and peer."""
    headers = {"x-forwarded-for": forwarded} if forwarded else {}
    return SimpleNamespace(headers=headers, client=SimpleNamespace(host=ip))


def test_direct_download_rejects_unknown_host(monkeypatch, tmp_path: Path):
    _patch_serverless(monkeypatch, tmp_path)

    with pytest.raises(HTTPException) as caught:
        serverless.download(serverless.UrlIn(url="https://example.com/not-a-video"), _request())

    assert caught.value.status_code == 422


def test_direct_download_requires_ffmpeg(monkeypatch, tmp_path: Path):
    _patch_serverless(monkeypatch, tmp_path)
    monkeypatch.setattr(serverless, "_tools_ready", lambda: False)

    with pytest.raises(HTTPException) as caught:
        serverless.download(serverless.UrlIn(url="https://youtu.be/dQw4w9WgXcQ"), _request())

    assert caught.value.status_code == 503


def test_direct_download_reports_job_failure(monkeypatch, tmp_path: Path):
    class _FailingJob:
        def __init__(self, url: str, format: str = "mp4") -> None:
            self.url = url
            self.format = format
            self.status = "queued"
            self.files: list[dict] = []
            self.error = "boom"
            self.hint = "Try again."

        def run(self, _settings: dict) -> None:
            self.status = "error"

    monkeypatch.setattr(serverless, "Job", _FailingJob)
    monkeypatch.setattr(serverless, "_tools_ready", lambda: True)
    monkeypatch.setattr(serverless.config, "DOWNLOADS_DIR", tmp_path)

    with pytest.raises(HTTPException) as caught:
        serverless.download(serverless.UrlIn(url="https://youtu.be/dQw4w9WgXcQ", format="mp3"), _request())

    assert caught.value.status_code == 502
    assert "boom" in caught.value.detail
    assert "Try again." in caught.value.detail


def test_direct_mp3_response_is_audio(monkeypatch, tmp_path: Path):
    _patch_serverless(monkeypatch, tmp_path)

    response = serverless.download(serverless.UrlIn(url="https://youtu.be/dQw4w9WgXcQ", format="mp3"), _request())

    assert _RecordingJob.instances[-1].format == "mp3"
    assert response.media_type == "audio/mpeg"
    assert 'filename="direct.mp3"' in response.headers["content-disposition"]


def test_direct_mp4_response_is_video(monkeypatch, tmp_path: Path):
    _patch_serverless(monkeypatch, tmp_path)

    response = serverless.download(serverless.UrlIn(url="https://youtu.be/dQw4w9WgXcQ"), _request())

    assert _RecordingJob.instances[-1].format == "mp4"
    assert response.media_type == "video/mp4"
    assert 'filename="direct.mp4"' in response.headers["content-disposition"]


def test_direct_download_is_rate_limited(monkeypatch, tmp_path: Path):
    _patch_serverless(monkeypatch, tmp_path)
    monkeypatch.setattr(serverless, "_limiter", ratelimit.SlidingWindow(1))
    request = _request()

    serverless.download(serverless.UrlIn(url="https://youtu.be/dQw4w9WgXcQ"), request)
    with pytest.raises(HTTPException) as caught:
        serverless.download(serverless.UrlIn(url="https://youtu.be/dQw4w9WgXcQ"), request)

    assert caught.value.status_code == 429
    assert caught.value.headers == {"Retry-After": "60"}


def test_rate_limit_does_not_block_other_clients(monkeypatch, tmp_path: Path):
    _patch_serverless(monkeypatch, tmp_path)
    monkeypatch.setattr(serverless, "_limiter", ratelimit.SlidingWindow(1))

    serverless.download(
        serverless.UrlIn(url="https://youtu.be/dQw4w9WgXcQ"),
        _request(forwarded="198.51.100.1"),
    )
    response = serverless.download(
        serverless.UrlIn(url="https://youtu.be/dQw4w9WgXcQ"),
        _request(forwarded="198.51.100.2"),
    )

    assert response.media_type == "video/mp4"


def test_preview_passes_normalised_url(monkeypatch):
    seen: dict = {}

    def fake_preview(url: str, settings: dict) -> dict:
        seen["url"] = url
        return {"url": url, "title": "clip"}

    monkeypatch.setattr(main.downloader, "preview", fake_preview)

    payload = main.preview_url(main.UrlIn(url="https://youtu.be/jNQXAC9IVRw?t=5"))

    assert seen["url"] == "https://www.youtube.com/watch?v=jNQXAC9IVRw"
    assert payload["title"] == "clip"


def test_preview_rejects_unknown_host():
    with pytest.raises(HTTPException) as caught:
        main.preview_url(main.UrlIn(url="https://example.com/not-a-video"))

    assert caught.value.status_code == 422


def test_preview_reports_download_error(monkeypatch):
    def boom(url: str, settings: dict) -> dict:
        raise downloader.DownloadError("YouTube is asking for a sign-in check on this connection.")

    monkeypatch.setattr(main.downloader, "preview", boom)

    with pytest.raises(HTTPException) as caught:
        main.preview_url(main.UrlIn(url="https://youtu.be/jNQXAC9IVRw"))

    assert caught.value.status_code == 422
    assert "sign-in check" in caught.value.detail
