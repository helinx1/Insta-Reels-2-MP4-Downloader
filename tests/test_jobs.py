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