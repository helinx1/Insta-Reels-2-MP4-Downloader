"""Tests for backend.config.cleanup_cache."""

from __future__ import annotations

import os
import time
from pathlib import Path

from backend import config


def _age(path: Path, days: float) -> None:
    stamp = time.time() - days * 86400
    os.utime(path, (stamp, stamp))


def test_cleanup_cache_removes_stale_files(tmp_path, monkeypatch):
    cache = tmp_path / "cache"
    cache.mkdir()
    old = cache / "old.txt"
    old.write_text("x")
    _age(old, 10)
    fresh = cache / "fresh.txt"
    fresh.write_text("y")
    monkeypatch.setattr(config, "CACHE_DIR", cache)
    monkeypatch.delenv("CACHE_CLEANUP_DAYS", raising=False)

    assert config.cleanup_cache() == 1
    assert not old.exists()
    assert fresh.exists()


def test_cleanup_cache_nested_and_respects_age(tmp_path, monkeypatch):
    cache = tmp_path / "cache"
    (cache / "sub").mkdir(parents=True)
    f = cache / "sub" / "f.txt"
    f.write_text("x")
    _age(f, 3)
    monkeypatch.setattr(config, "CACHE_DIR", cache)
    monkeypatch.delenv("CACHE_CLEANUP_DAYS", raising=False)

    assert config.cleanup_cache(5) == 0
    assert f.exists()
    assert config.cleanup_cache(2) == 1
    assert not f.exists()


def test_cleanup_cache_disabled_values(tmp_path, monkeypatch):
    cache = tmp_path / "cache"
    cache.mkdir()
    f = cache / "f.txt"
    f.write_text("x")
    _age(f, 10)
    monkeypatch.setattr(config, "CACHE_DIR", cache)

    assert config.cleanup_cache(0) == 0
    assert config.cleanup_cache(-1) == 0
    assert f.exists()


def test_cleanup_cache_missing_dir(tmp_path, monkeypatch):
    monkeypatch.setattr(config, "CACHE_DIR", tmp_path / "nope")
    assert config.cleanup_cache() == 0


def test_cleanup_cache_invalid_env_falls_back(tmp_path, monkeypatch):
    cache = tmp_path / "cache"
    cache.mkdir()
    old = cache / "old.txt"
    old.write_text("x")
    _age(old, 10)
    monkeypatch.setattr(config, "CACHE_DIR", cache)
    monkeypatch.setenv("CACHE_CLEANUP_DAYS", "not-a-number")

    assert config.cleanup_cache() == 1
    assert not old.exists()


def test_cleanup_cache_env_override(tmp_path, monkeypatch):
    cache = tmp_path / "cache"
    cache.mkdir()
    f = cache / "f.txt"
    f.write_text("x")
    _age(f, 3)
    monkeypatch.setattr(config, "CACHE_DIR", cache)
    monkeypatch.setenv("CACHE_CLEANUP_DAYS", "2")

    assert config.cleanup_cache() == 1
    assert not f.exists()