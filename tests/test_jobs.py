"""Tests for backend.jobs helpers."""

from __future__ import annotations

import time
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


def test_job_set_transfer_initial(tmp_path: Path):
    job = jobs.Job("https://example.com")
    job.set_transfer(0, 1000)
    assert job.downloaded_bytes == 0
    assert job.total_bytes == 1000
    # speed stays 0 on a zero delta, so no ETA.
    assert job.eta is None


def test_job_set_transfer_computes_speed_and_eta():
    job = jobs.Job("https://example.com")
    job._last_time = time.time() - 1.0
    job.set_transfer(500, 1000)
    assert job.downloaded_bytes == 500
    assert job.total_bytes == 1000
    assert job.speed > 0
    assert job.eta is not None


def test_job_set_transfer_no_eta_when_complete():
    job = jobs.Job("https://example.com")
    job._last_time = time.time() - 1.0
    job.set_transfer(1000, 1000)
    assert job.eta is None


def test_job_set_transfer_zero_total():
    job = jobs.Job("https://example.com")
    job._last_time = time.time() - 1.0
    job.set_transfer(10, 0)
    assert job.total_bytes == 0
    assert job.eta is None


def test_job_set_transfer_negative_delta_keeps_speed():
    job = jobs.Job("https://example.com")
    job.speed = 42.0
    job._last_bytes = 500
    job._last_time = time.time() - 1.0
    job.set_transfer(300, 1000)
    assert job.downloaded_bytes == 300
    # negative delta means speed is not recomputed
    assert job.speed == 42.0


def test_job_set_transfer_smoothing():
    job = jobs.Job("https://example.com")
    job.speed = 100.0
    job._last_time = time.time() - 1.0
    job.set_transfer(50, 1000)
    # smoothed: 0.6 * 100 + 0.4 * 50
    assert job.speed == pytest.approx(80.0, rel=1e-3)