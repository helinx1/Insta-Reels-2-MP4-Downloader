"""Tests for the Vercel KV-backed history store (backend/kvstore.py)."""

from __future__ import annotations

import pytest

from backend import kvstore

KEY = "reel:history"


class FakeRedis:
    """Minimal Redis list semantics used by the tests."""

    def __init__(self) -> None:
        self.items: list[str] = []

    def lpush(self, key, *values):
        for value in reversed(values):
            self.items.insert(0, value)
        return len(values)

    def ltrim(self, key, start, stop):
        self.items = self.items[start : stop + 1]
        return 0

    def lrange(self, key, start, stop):
        if stop == -1:
            return list(self.items[start:])
        return list(self.items[start : stop + 1])

    def lrem(self, key, count, value):
        removed = 0
        while removed < count and value in self.items:
            self.items.remove(value)
            removed += 1
        return removed

    def expire(self, key, seconds):
        pass


@pytest.fixture()
def fake_kv(monkeypatch):
    """Patch kvstore._redis to return a FakeRedis instance (KV considered configured)."""
    monkeypatch.setenv("KV_REST_API_URL", "https://fake.example")
    monkeypatch.setenv("KV_REST_API_TOKEN", "fake-token")
    fake = FakeRedis()

    def _redis():
        return fake

    monkeypatch.setattr(kvstore, "_redis", _redis)
    return fake


@pytest.fixture()
def no_kv(monkeypatch):
    for name in ("KV_REST_API_URL", "KV_REST_API_TOKEN", "KV_URL",
                  "UPSTASH_REDIS_REST_URL", "UPSTASH_REDIS_REST_TOKEN"):
        monkeypatch.delenv(name, raising=False)


def test_unconfigured_store_is_inert(no_kv):
    assert not kvstore.configured()
    assert kvstore.load_history() == []
    # save/delete must be no-ops, not raise
    kvstore.save_history({"id": "job1", "url": "u", "platform": "youtube",
                          "format": "mp4", "title": "t"})
    assert kvstore.delete_history("job1") == 0
    # No network access attempted
    assert not kvstore.configured()


def test_configured_reads_upstash_names(monkeypatch):
    monkeypatch.setenv("UPSTASH_REDIS_REST_URL", "https://x")
    monkeypatch.setenv("UPSTASH_REDIS_REST_TOKEN", "t")
    assert kvstore.configured()
    for name in ("KV_REST_API_URL", "KV_REST_API_TOKEN"):
        monkeypatch.delenv(name, raising=False)
    assert kvstore.configured()


def test_save_prepends_and_caps_at_200(fake_kv):
    for i in range(205):
        kvstore.save_history({
            "id": f"job{i:03}",
            "url": f"https://e.com/{i}",
            "platform": "youtube",
            "format": "mp4",
            "title": f"Clip {i}",
        })
    rows = kvstore.load_history()
    assert len(rows) == 200
    # newest first, oldest (job000..job004) dropped
    assert rows[0]["id"] == "job204"
    assert rows[-1]["id"] == "job005"
    assert "job000" not in [r["id"] for r in rows]


def test_save_allows_duplicate_urls(fake_kv):
    for job_id in ("job1", "job2"):
        kvstore.save_history({
            "id": job_id,
            "url": "https://www.youtube.com/watch?v=abc",
            "platform": "youtube",
            "format": "mp4",
            "title": job_id,
        })
    rows = kvstore.load_history()
    assert [r["id"] for r in rows] == ["job2", "job1"]


def test_load_filters_by_platform_and_query(fake_kv):
    for job_id, platform, title in (
        ("job1", "youtube", "Funny Cat Video"),
        ("job2", "instagram", "Dance Reel"),
        ("job3", "instagram", "Cooking TikTok"),
    ):
        kvstore.save_history({
            "id": job_id,
            "url": "https://e.com",
            "platform": platform,
            "format": "mp4",
            "title": title,
            "uploader": "Some Creator",
        })
    yt = kvstore.load_history(platform="youtube")
    assert [r["id"] for r in yt] == ["job1"]
    found = kvstore.load_history(q="dance")
    assert [r["id"] for r in found] == ["job2"]
    found = kvstore.load_history(q="REEL")
    assert [r["id"] for r in found] == ["job2"]  # case-insensitive title match
    found = kvstore.load_history(q="CREATOR")
    assert len(found) == 3  # uploader is searched too


def test_delete_removes_only_matching_id(fake_kv):
    for job_id in ("job1", "job2", "job3"):
        kvstore.save_history({
            "id": job_id,
            "url": "https://e.com",
            "platform": "youtube",
            "format": "mp4",
            "title": job_id,
        })
    n = kvstore.delete_history("job1")
    assert n == 1
    rows = kvstore.load_history()
    assert [r["id"] for r in rows] == ["job3", "job2"]
    assert kvstore.delete_history("nope") == 0
    assert len(kvstore.load_history()) == 2
