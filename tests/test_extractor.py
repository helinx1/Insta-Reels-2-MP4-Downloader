"""Tests for backend.extractor.normalize_url."""

from __future__ import annotations

import pytest

from backend.extractor import InvalidUrl, normalize_url, platform_of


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


def test_youtube_watch_strips_playlist_and_timestamp():
    raw = "https://www.youtube.com/watch?v=dQw4w9WgXcQ&list=PL123abc&t=42s&si=track"
    assert normalize_url(raw) == "https://www.youtube.com/watch?v=dQw4w9WgXcQ"


def test_youtube_short_link():
    assert normalize_url("https://youtu.be/dQw4w9WgXcQ?si=abc") == (
        "https://www.youtube.com/watch?v=dQw4w9WgXcQ"
    )


def test_youtube_shorts_live_and_embed():
    expected = "https://www.youtube.com/watch?v=dQw4w9WgXcQ"
    assert normalize_url("https://www.youtube.com/shorts/dQw4w9WgXcQ") == expected
    assert normalize_url("https://www.youtube.com/live/dQw4w9WgXcQ?feature=share") == expected
    assert normalize_url("https://www.youtube.com/embed/dQw4w9WgXcQ") == expected
    assert normalize_url("https://www.youtube-nocookie.com/embed/dQw4w9WgXcQ") == expected


def test_youtube_mobile_and_music_hosts():
    expected = "https://www.youtube.com/watch?v=dQw4w9WgXcQ"
    assert normalize_url("https://m.youtube.com/watch?v=dQw4w9WgXcQ") == expected
    assert normalize_url("https://music.youtube.com/watch?v=dQw4w9WgXcQ") == expected


def test_youtube_bad_id_rejected():
    with pytest.raises(InvalidUrl):
        normalize_url("https://youtu.be/short")


def test_youtube_playlist_and_channel_rejected():
    with pytest.raises(InvalidUrl):
        normalize_url("https://www.youtube.com/playlist?list=PL123")
    with pytest.raises(InvalidUrl):
        normalize_url("https://www.youtube.com/channel/UC123")
    with pytest.raises(InvalidUrl):
        normalize_url("https://www.youtube.com/@somechannel")


def test_platform_of_recognises_both_sites():
    assert platform_of("https://www.instagram.com/reel/ABC123xyz/") == "instagram"
    assert platform_of("https://www.youtube.com/watch?v=dQw4w9WgXcQ") == "youtube"
    assert platform_of("https://youtu.be/dQw4w9WgXcQ") == "youtube"