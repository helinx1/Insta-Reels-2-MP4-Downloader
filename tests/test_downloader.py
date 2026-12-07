"""Tests for backend.downloader helpers."""

from __future__ import annotations

from pathlib import Path
from types import SimpleNamespace

import pytest

from backend import downloader


def test_friendly_error_login():
    assert "cookies" in downloader.friendly_error("Login required").lower()


def test_friendly_error_rate_limit():
    assert "rate-limiting" in downloader.friendly_error("HTTP 429 too many requests")


def test_friendly_error_private():
    assert "private account" in downloader.friendly_error("This account is private")


def test_friendly_error_unavailable():
    assert "unavailable" in downloader.friendly_error("video not available 404")


def test_friendly_error_unsupported():
    assert "yt-dlp can read" in downloader.friendly_error("unsupported url")


def test_friendly_error_timeout():
    assert "reach Instagram" in downloader.friendly_error("connection timed out")


def test_friendly_error_unknown_returns_empty():
    assert downloader.friendly_error("something weird") == ""


def test_clean_error_strips_error_prefix():
    assert downloader.clean_error("ERROR: foo bar") == "foo bar"


def test_clean_error_splits_report():
    assert downloader.clean_error("boom; please report this issue on github") == "boom"


def test_clean_error_empty_fallback():
    assert downloader.clean_error("") == "The download failed for an unknown reason."


def test_friendly_error_youtube_bot_check():
    hint = downloader.friendly_error("Sign in to confirm you're not a bot", "youtube")
    assert "sign-in check" in hint
    assert "Instagram" not in hint


def test_friendly_error_youtube_rate_limit():
    hint = downloader.friendly_error("HTTP 429 too many requests", "youtube")
    assert "YouTube is rate-limiting" in hint


def test_friendly_error_youtube_unavailable():
    hint = downloader.friendly_error("Video unavailable", "youtube")
    assert "YouTube says this video is unavailable" in hint


def test_friendly_error_youtube_private():
    hint = downloader.friendly_error("This video is members-only", "youtube")
    assert "private or members-only" in hint


@pytest.mark.parametrize(
    "message",
    [
        "Sign in to confirm you're not a bot",
        "HTTP Error 403: Forbidden",
        "HTTP 429 too many requests",
        "This video is private",
        "Video unavailable",
        "unsupported url",
        "connection timed out",
    ],
)
def test_youtube_hints_never_mention_instagram(message: str):
    hint = downloader.friendly_error(message, "youtube")

    assert hint
    assert "instagram" not in hint.lower()
    assert "cookies" not in hint.lower()


def _options(url: str, fmt: str):
    job = SimpleNamespace(url=url, platform=None, format=fmt)
    return downloader._build_options(job, {}, Path("."))


def test_options_youtube_mp4_caps_and_noplaylist():
    options = _options("https://www.youtube.com/watch?v=dQw4w9WgXcQ", "mp4")
    assert "height<=1080" in options["format"]
    assert options["noplaylist"] is True
    assert options["merge_output_format"] == "mp4"


def test_options_youtube_mp3_downloads_audio_only():
    options = _options("https://www.youtube.com/watch?v=dQw4w9WgXcQ", "mp3")
    assert options["format"] == "ba[ext=m4a]/ba/b"
    assert options["noplaylist"] is True
    assert "merge_output_format" not in options


def test_options_instagram_mp4_keeps_carousels():
    options = _options("https://www.instagram.com/reel/ABC123xyz/", "mp4")
    assert options["noplaylist"] is False
    assert "height<=1080" not in options["format"]


def test_options_instagram_mp3_audio_only():
    options = _options("https://www.instagram.com/reel/ABC123xyz/", "mp3")
    assert options["format"] == "ba[ext=m4a]/ba/b"
    assert options["noplaylist"] is True


def _stub_youtube_dl(monkeypatch, info=None, error=None):
    """Replace YoutubeDL with a recorder so preview() never touches the network."""
    seen: dict = {}

    class _FakeYDL:
        def __init__(self, options):
            seen["options"] = options

        def __enter__(self):
            return self

        def __exit__(self, *_exc):
            return False

        def extract_info(self, url, download=True):
            seen["url"] = url
            seen["download"] = download
            if error is not None:
                raise error
            return info

    monkeypatch.setattr(downloader, "YoutubeDL", _FakeYDL)
    return seen


def test_preview_returns_metadata(monkeypatch):
    seen = _stub_youtube_dl(
        monkeypatch,
        {
            "title": "Me at the zoo",
            "uploader": "jawed",
            "thumbnail": "https://i.ytimg.com/vi/jNQXAC9IVRw/0.jpg",
            "duration": 19,
        },
    )

    data = downloader.preview("https://www.youtube.com/watch?v=jNQXAC9IVRw", {})

    assert data == {
        "url": "https://www.youtube.com/watch?v=jNQXAC9IVRw",
        "platform": "youtube",
        "title": "Me at the zoo",
        "uploader": "jawed",
        "thumbnail": "https://i.ytimg.com/vi/jNQXAC9IVRw/0.jpg",
        "duration": 19,
    }
    assert seen["options"]["skip_download"] is True
    assert seen["options"]["noplaylist"] is True
    assert "cookiefile" not in seen["options"]
    assert "cookiesfrombrowser" not in seen["options"]
    assert seen["download"] is False


def test_preview_reads_first_entry(monkeypatch):
    _stub_youtube_dl(monkeypatch, {"entries": [{"title": "Reel one", "duration": 12}]})

    data = downloader.preview("https://www.instagram.com/reel/ABC123xyz/", {})

    assert data["platform"] == "instagram"
    assert data["title"] == "Reel one"
    assert data["duration"] == 12


def test_preview_defaults_title_and_uses_channel(monkeypatch):
    _stub_youtube_dl(monkeypatch, {"channel": "Some Channel"})

    data = downloader.preview("https://youtu.be/jNQXAC9IVRw", {})

    assert data["title"] == "Untitled"
    assert data["uploader"] == "Some Channel"


def test_preview_maps_youtube_error(monkeypatch):
    _stub_youtube_dl(monkeypatch, error=RuntimeError("Sign in to confirm you're not a bot"))

    with pytest.raises(downloader.DownloadError) as caught:
        downloader.preview("https://youtu.be/jNQXAC9IVRw", {})

    assert "sign-in check" in str(caught.value)
    assert "instagram" not in str(caught.value).lower()


def test_preview_falls_back_to_clean_error(monkeypatch):
    _stub_youtube_dl(monkeypatch, error=RuntimeError("ERROR: something odd happened"))

    with pytest.raises(downloader.DownloadError) as caught:
        downloader.preview("https://youtu.be/jNQXAC9IVRw", {})

    assert str(caught.value) == "something odd happened"


def test_preview_passes_cookie_settings(monkeypatch, tmp_path):
    cookies = tmp_path / "cookies.txt"
    cookies.write_text("# Netscape HTTP Cookie File\n", encoding="utf-8")
    monkeypatch.setattr(downloader.config, "COOKIES_FILE", cookies)
    seen = _stub_youtube_dl(monkeypatch, {"title": "clip"})

    downloader.preview(
        "https://youtu.be/jNQXAC9IVRw",
        {"use_cookiefile": True, "cookies_from_browser": "firefox"},
    )

    assert seen["options"]["cookiefile"] == str(cookies)
    assert seen["options"]["cookiesfrombrowser"] == ("firefox",)


def test_preview_passes_impersonation_target(monkeypatch):
    seen = _stub_youtube_dl(monkeypatch, {"title": "clip"})
    monkeypatch.setattr(downloader, "_impersonate_target", lambda: "chrome")

    downloader.preview("https://youtu.be/jNQXAC9IVRw", {"impersonate": True})

    assert seen["options"]["impersonate"] == "chrome"
