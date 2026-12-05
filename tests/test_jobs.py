"""Tests for backend.jobs helpers."""

from __future__ import annotations

from pathlib import Path

import pytest

from backend import jobs


def test_safe_stem_basic():
    assert jobs.safe_stem("Hello World!") == "Hello World"


def test_safe_stem_empty_and_none():
    assert jobs.safe_stem("") == "instagram-video"
    assert jobs.safe_stem(None) == "instagram-video"
    assert jobs.safe_stem("!!!") == "instagram-video"


def test_safe_stem_truncates_to_80():
    long = "a" * 200
    assert len(jobs.safe_stem(long)) <= 80


def test_safe_stem_windows_reserved():
    assert jobs.safe_stem("con") == "instagram-video-con"
    assert jobs.safe_stem("CON") == "instagram-video-CON"


def test_safe_stem_custom_fallback():
    assert jobs.safe_stem("", fallback="clip") == "clip"
    assert jobs.safe_stem(None, fallback="clip") == "clip"


def test_unique_path_no_collision(tmp_path: Path):
    path = jobs.unique_path(tmp_path, "clip")
    assert path == tmp_path / "clip.mp4"
    assert not path.exists()


def test_unique_path_collision(tmp_path: Path):
    (tmp_path / "clip.mp4").write_text("x")
    path = jobs.unique_path(tmp_path, "clip")
    assert path.name == "clip (2).mp4"
    (tmp_path / "clip (2).mp4").write_text("x")
    path2 = jobs.unique_path(tmp_path, "clip")
    assert path2.name == "clip (3).mp4"


def test_unique_path_custom_suffix(tmp_path: Path):
    path = jobs.unique_path(tmp_path, "clip", ".mkv")
    assert path.name == "clip.mkv"


def test_unique_path_mp3(tmp_path: Path):
    path = jobs.unique_path(tmp_path, "clip", ".mp3")
    assert path.name == "clip.mp3"


def test_job_records_platform_and_format():
    job = jobs.Job("https://www.youtube.com/watch?v=dQw4w9WgXcQ", format="mp3")
    payload = job.to_dict()
    assert payload["platform"] == "youtube"
    assert payload["format"] == "mp3"


def test_job_unknown_format_defaults_to_mp4():
    job = jobs.Job("https://www.instagram.com/reel/ABC123xyz/", format="webm")
    assert job.format == "mp4"
    assert job.platform == "instagram"


def test_job_set_transfer_initial(monkeypatch):
    job = jobs.Job("https://example.com")
    monkeypatch.setattr(jobs.time, "time", lambda: 1.0)
    job._last_time = 0.0
    job._last_bytes = 0
    job.set_transfer(0, 1000)
    assert job.downloaded_bytes == 0
    assert job.total_bytes == 1000
    assert job.speed == 0.0
    assert job.eta is None


def test_job_set_transfer_computes_speed_and_eta(monkeypatch):
    job = jobs.Job("https://example.com")
    monkeypatch.setattr(jobs.time, "time", lambda: 1.0)
    job._last_time = 0.0
    job._last_bytes = 0
    job.set_transfer(500, 1000)
    assert job.downloaded_bytes == 500
    assert job.total_bytes == 1000
    assert job.speed == pytest.approx(500.0)
    assert job.eta == pytest.approx(1.0)


def test_job_set_transfer_no_eta_when_complete(monkeypatch):
    job = jobs.Job("https://example.com")
    monkeypatch.setattr(jobs.time, "time", lambda: 1.0)
    job._last_time = 0.0
    job._last_bytes = 0
    job.set_transfer(1000, 1000)
    assert job.eta is None


def test_job_set_transfer_zero_total(monkeypatch):
    job = jobs.Job("https://example.com")
    monkeypatch.setattr(jobs.time, "time", lambda: 1.0)
    job._last_time = 0.0
    job._last_bytes = 0
    job.set_transfer(10, 0)
    assert job.total_bytes == 0
    assert job.eta is None


def test_job_set_transfer_negative_delta_keeps_speed(monkeypatch):
    job = jobs.Job("https://example.com")
    job.speed = 42.0
    monkeypatch.setattr(jobs.time, "time", lambda: 1.0)
    job._last_time = 0.0
    job._last_bytes = 500
    job.set_transfer(300, 1000)
    assert job.downloaded_bytes == 300
    assert job.speed == 42.0


def test_job_set_transfer_smoothing(monkeypatch):
    job = jobs.Job("https://example.com")
    job.speed = 100.0
    monkeypatch.setattr(jobs.time, "time", lambda: 1.0)
    job._last_time = 0.0
    job._last_bytes = 0
    job.set_transfer(50, 1000)
    assert job.speed == pytest.approx(80.0)


def _patch_mp3_run(monkeypatch, tmp_path: Path, title: str | None):
    """Wire Job.run to a fake download plus a fake MP3 conversion."""
    source = tmp_path / "01.m4a"
    source.write_bytes(b"audio")
    downloads = tmp_path / "downloads"
    downloads.mkdir()
    monkeypatch.setattr(jobs.config, "DOWNLOADS_DIR", downloads)
    monkeypatch.setattr(jobs.config, "CACHE_DIR", tmp_path / "cache")
    monkeypatch.setattr(
        jobs.downloader,
        "run",
        lambda _job, _settings, _workdir: {"files": [source], "title": title, "duration": None},
    )

    def fake_to_mp3(_source, target, on_progress=None):
        target.write_bytes(b"mp3-bytes")
        if on_progress:
            on_progress(1.0)
        return {"mode": "audio", "size": 9, "duration": 19.0, "width": 0, "height": 0}

    monkeypatch.setattr(jobs.converter, "to_mp3", fake_to_mp3)


def test_job_run_mp3_branch_writes_audio(tmp_path: Path, monkeypatch):
    _patch_mp3_run(monkeypatch, tmp_path, "Me at the zoo")
    job = jobs.Job("https://www.youtube.com/watch?v=jNQXAC9IVRw", format="mp3")

    job.run({})

    assert job.status == "ready"
    assert job.stage == "Ready"
    assert job.progress == 1.0
    assert job.duration == 19.0
    item = job.files[0]
    assert item["name"] == "Me at the zoo.mp3"
    assert item["mode"] == "audio"
    assert item["width"] == 0
    assert item["height"] == 0
    assert job.to_dict()["format"] == "mp3"


def test_job_run_mp3_falls_back_to_platform_stem(tmp_path: Path, monkeypatch):
    _patch_mp3_run(monkeypatch, tmp_path, None)
    job = jobs.Job("https://www.youtube.com/watch?v=jNQXAC9IVRw", format="mp3")

    job.run({})

    assert job.files[0]["name"] == "youtube-audio.mp3"


def _patch_mp4_run(monkeypatch, tmp_path: Path, files: list[Path], title: str | None):
    downloads = tmp_path / "downloads"
    downloads.mkdir()
    monkeypatch.setattr(jobs.config, "DOWNLOADS_DIR", downloads)
    monkeypatch.setattr(jobs.config, "CACHE_DIR", tmp_path / "cache")
    monkeypatch.setattr(
        jobs.downloader,
        "run",
        lambda _job, _settings, _workdir: {"files": files, "title": title, "duration": 4.0},
    )

    def fake_to_mp4(_source, target, on_progress=None):
        target.write_bytes(b"mp4")
        if on_progress:
            on_progress(1.0)
        return {"mode": "remux", "size": 3, "width": 720, "height": 1280}

    monkeypatch.setattr(jobs.converter, "to_mp4", fake_to_mp4)


def test_job_run_mp4_carousel_names_each_file(tmp_path: Path, monkeypatch):
    first = tmp_path / "01.mp4"
    second = tmp_path / "02.mp4"
    first.write_bytes(b"a")
    second.write_bytes(b"b")
    _patch_mp4_run(monkeypatch, tmp_path, [first, second], "Carousel")
    job = jobs.Job("https://www.instagram.com/reel/ABC123xyz/", format="mp4")

    job.run({})

    assert job.status == "ready"
    assert [item["name"] for item in job.files] == ["Carousel 1.mp4", "Carousel 2.mp4"]
    assert [item["mode"] for item in job.files] == ["remux", "remux"]
    assert job.files[1]["width"] == 720


def test_job_run_stops_when_cancelled(tmp_path: Path, monkeypatch):
    source = tmp_path / "01.mp4"
    source.write_bytes(b"a")
    _patch_mp4_run(monkeypatch, tmp_path, [source], "Clip")
    job = jobs.Job("https://www.youtube.com/watch?v=jNQXAC9IVRw", format="mp4")
    job.cancel_event.set()

    job.run({})

    assert job.status == "cancelled"
    assert job.stage == "Stopped"
    assert job.files == []


def test_job_run_records_friendly_hint_on_error(tmp_path: Path, monkeypatch):
    monkeypatch.setattr(jobs.config, "CACHE_DIR", tmp_path / "cache")
    monkeypatch.setattr(jobs.config, "DOWNLOADS_DIR", tmp_path / "downloads")

    def explode(_job, _settings, _workdir):
        raise jobs.downloader.DownloadError("Sign in to confirm you're not a bot")

    monkeypatch.setattr(jobs.downloader, "run", explode)
    job = jobs.Job("https://www.youtube.com/watch?v=jNQXAC9IVRw", format="mp3")

    job.run({})

    assert job.status == "error"
    assert job.stage == "Failed"
    assert "sign-in check" in (job.hint or "")
    assert "Instagram" not in (job.hint or "")


def test_job_run_errors_when_nothing_downloaded(tmp_path: Path, monkeypatch):
    monkeypatch.setattr(jobs.config, "CACHE_DIR", tmp_path / "cache")
    monkeypatch.setattr(jobs.config, "DOWNLOADS_DIR", tmp_path / "downloads")
    monkeypatch.setattr(
        jobs.downloader,
        "run",
        lambda _job, _settings, _workdir: {"files": [], "title": "Empty", "duration": None},
    )
    job = jobs.Job("https://www.instagram.com/reel/ABC123xyz/", format="mp3")

    job.run({})

    assert job.status == "error"
    assert "No video found" in (job.error or "")


def test_manager_create_and_retry_preserve_format(monkeypatch):
    submitted: list[jobs.Job] = []

    class _Pool:
        def submit(self, _fn, job: jobs.Job, _settings: dict) -> None:
            submitted.append(job)

    monkeypatch.setattr(jobs.config, "load_settings", lambda: {})
    manager = jobs.JobManager()
    manager._pool = _Pool()  # type: ignore[assignment]

    first = manager.create("https://www.youtube.com/watch?v=jNQXAC9IVRw", "mp3")
    assert first.format == "mp3"
    assert first.platform == "youtube"

    retry = manager.create(first.url, first.format)
    assert retry.format == "mp3"
    assert retry.id != first.id
    assert [job.format for job in submitted] == ["mp3", "mp3"]
    assert [job.platform for job in submitted] == ["youtube", "youtube"]