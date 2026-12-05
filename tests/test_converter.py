"""Tests for backend.converter's MP3 path."""

from __future__ import annotations

from pathlib import Path
from types import SimpleNamespace

import pytest

from backend import converter


def test_mp3_command_uses_lame_and_drops_video(tmp_path: Path):
    command = converter._mp3_command("ffmpeg", tmp_path / "in.m4a", tmp_path / "out.mp3")
    assert command[0] == "ffmpeg"
    assert "-vn" in command
    assert command[command.index("-c:a") + 1] == "libmp3lame"
    assert command[command.index("-b:a") + 1] == "192k"
    assert command[command.index("-map") + 1] == "a:0"


def test_to_mp3_returns_audio_payload(tmp_path: Path, monkeypatch):
    src = tmp_path / "in.m4a"
    src.write_bytes(b"source")
    dst = tmp_path / "out.mp3"
    monkeypatch.setattr(converter, "_require_ffmpeg", lambda: "ffmpeg")
    monkeypatch.setattr(
        converter,
        "inspect",
        lambda _path: {"has_video": False, "acodec": "aac", "duration": 12.5},
    )

    def fake_run(command, **_kwargs):
        dst.write_bytes(b"mp3-bytes")
        return SimpleNamespace(returncode=0, stderr="")

    monkeypatch.setattr(converter.subprocess, "run", fake_run)
    seen: list[float] = []
    result = converter.to_mp3(src, dst, on_progress=seen.append)

    assert result["mode"] == "audio"
    assert result["size"] == len(b"mp3-bytes")
    assert result["duration"] == 12.5
    assert result["width"] == result["height"] == 0
    assert result["has_video"] is False
    assert result["acodec"] == "mp3"
    assert seen == [1.0]


def test_to_mp3_runs_without_a_progress_callback(tmp_path: Path, monkeypatch):
    src = tmp_path / "in.m4a"
    src.write_bytes(b"source")
    dst = tmp_path / "out.mp3"
    monkeypatch.setattr(converter, "_require_ffmpeg", lambda: "ffmpeg")
    monkeypatch.setattr(
        converter,
        "inspect",
        lambda _path: {"has_video": False, "acodec": "aac", "duration": 2.0},
    )

    def fake_run(_command, **_kwargs):
        dst.write_bytes(b"mp3")
        return SimpleNamespace(returncode=0, stderr="")

    monkeypatch.setattr(converter.subprocess, "run", fake_run)

    result = converter.to_mp3(src, dst)

    assert result["size"] == len(b"mp3")
    assert result["mode"] == "audio"


def test_to_mp3_rejects_video_without_audio(tmp_path: Path, monkeypatch):
    monkeypatch.setattr(converter, "_require_ffmpeg", lambda: "ffmpeg")
    monkeypatch.setattr(
        converter,
        "inspect",
        lambda _path: {"has_video": True, "acodec": None, "duration": 5.0},
    )
    with pytest.raises(converter.ConversionError, match="no audio track"):
        converter.to_mp3(tmp_path / "in.mp4", tmp_path / "out.mp3")


def test_to_mp3_rejects_empty_output(tmp_path: Path, monkeypatch):
    monkeypatch.setattr(converter, "_require_ffmpeg", lambda: "ffmpeg")
    monkeypatch.setattr(
        converter,
        "inspect",
        lambda _path: {"has_video": False, "acodec": "aac", "duration": 5.0},
    )
    monkeypatch.setattr(
        converter.subprocess,
        "run",
        lambda *_args, **_kwargs: SimpleNamespace(returncode=0, stderr=""),
    )
    with pytest.raises(converter.ConversionError, match="could not write the MP3"):
        converter.to_mp3(tmp_path / "in.m4a", tmp_path / "out.mp3")


def test_to_mp3_reports_ffmpeg_failure(tmp_path: Path, monkeypatch):
    monkeypatch.setattr(converter, "_require_ffmpeg", lambda: "ffmpeg")
    monkeypatch.setattr(
        converter,
        "inspect",
        lambda _path: {"has_video": False, "acodec": "aac", "duration": 5.0},
    )
    monkeypatch.setattr(
        converter.subprocess,
        "run",
        lambda *_args, **_kwargs: SimpleNamespace(returncode=1, stderr="encoder missing"),
    )
    with pytest.raises(converter.ConversionError, match="could not write the MP3"):
        converter.to_mp3(tmp_path / "in.m4a", tmp_path / "out.mp3")
