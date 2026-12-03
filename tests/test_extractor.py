"""Tests for backend.extractor.normalize_url."""

from __future__ import annotations

import pytest

from backend.extractor import InvalidUrl, normalize_url


def test_reel_link_is_canonicalized():
    raw = "https://www.instagram.com/reel/Df0DoVpmTBI/?utm_source=ig_web_copy_link"
    assert normalize_url(raw) == "https://www.instagram.com/reel/Df0DoVpmTBI/"


def test_p_and_tv_kinds():
    assert normalize_url("https://instagram.com/p/ABC123xyz/") == "https://www.instagram.com/p/ABC123xyz/"
    assert normalize_url("https://m.instagram.com/tv/ABC123xyz/") == "https://www.instagram.com/tv/ABC123xyz/"


def test_share_link():
    assert normalize_url("https://www.instagram.com/share/abc/XYZ/") == "https://www.instagram.com/share/abc/XYZ/"


def test_non_instagram_rejected():
    with pytest.raises(InvalidUrl):
        normalize_url("https://example.com/reel/ABC123xyz/")


def test_stories_rejected():
    with pytest.raises(InvalidUrl):
        normalize_url("https://www.instagram.com/stories/foo/123/")


def test_empty_rejected():
    with pytest.raises(InvalidUrl):
        normalize_url("")


def test_host_normalization_adds_scheme():
    assert normalize_url("instagram.com/reel/ABC123xyz/") == "https://www.instagram.com/reel/ABC123xyz/"