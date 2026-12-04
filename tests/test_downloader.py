"""Tests for backend.downloader helpers."""

from __future__ import annotations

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


def test_clean_error_strips_whitespace():
    assert downloader.clean_error("  hi  ") == "hi"