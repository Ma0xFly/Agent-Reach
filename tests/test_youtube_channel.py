# -*- coding: utf-8 -*-
"""Dedicated tests for the ``youtube`` channel.

YouTube's readiness is layered: yt-dlp must probe alive (missing / broken /
unrunnable are distinct), a JS runtime is mandatory (deno works out of the
box, Node needs an explicit ``--js-runtimes`` config), and transcription
readiness (whisper provider + ffmpeg/ffprobe) is surfaced for ``doctor`` without
gating the backend. These tests stub ``probe_command`` / ``shutil.which``
so every branch runs offline. Follow-up to #331 — extends dedicated
channel coverage after rss (#360), github (#361), web (#363),
reddit (#364), xueqiu (#365) and v2ex (#366).
"""

import json
from pathlib import Path

import pytest

from agent_reach.channels import youtube as _yt
from agent_reach.channels.youtube import YouTubeChannel


def _which(*present):
    """shutil.which side effect: returns a path for the named tools present."""
    return lambda name: f"/usr/bin/{name}" if name in present else None


# --- can_handle ---

def test_can_handle_matches_youtube_hosts():
    ch = YouTubeChannel()
    for url in [
        "https://www.youtube.com/watch?v=abc",
        "https://youtu.be/abc",
        "https://m.youtube.com/watch?v=abc",
        "https://YOUTUBE.COM/shorts/x",
    ]:
        assert ch.can_handle(url) is True, url
    for url in ["https://example.com", "https://vimeo.com/123", ""]:
        assert ch.can_handle(url) is False, url


# --- _has_js_runtime_config ---









# --- check(): yt-dlp probe states ---







# --- check(): JS runtime gating (backend stays yt-dlp once the probe is ok) ---











def test_constraints_pin_ytdlp_to_current_stable_release():
    constraints = Path(__file__).parents[1] / "constraints.txt"
    pin = next(
        line
        for line in constraints.read_text(encoding="utf-8").splitlines()
        if line.startswith("yt-dlp==")
    )

    assert pin == "yt-dlp==2026.8.19"


def test_project_installs_official_ytdlp_default_dependencies():
    root = Path(__file__).parents[1]
    pyproject = (root / "pyproject.toml").read_text(encoding="utf-8")
    constraints = (root / "constraints.txt").read_text(encoding="utf-8")

    assert '"yt-dlp[default]==2026.8.19"' in pyproject
    assert "yt-dlp-ejs==0.8.0" in constraints




# --- check(): transcription readiness surfaced (deno present so JS path is ok) ---









# --- search: relevance vs view-count sort ---


def _fake_search_run(monkeypatch, rows):
    """Capture the yt-dlp argv and return the given flat-playlist JSON rows."""
    seen = {}

    def fake_run(args, timeout, cwd=None, *, retry=True):
        seen["args"] = list(args)
        return "\n".join(json.dumps(r) for r in rows)

    monkeypatch.setattr(_yt, "_run_ytdlp", fake_run)
    return seen


def test_search_without_sort_uses_ytsearch(monkeypatch):
    seen = _fake_search_run(monkeypatch, [{"id": "abc", "title": "t", "view_count": 5}])
    items = _yt.YouTubeChannel()._ytdlp_search(query="omarchy", limit=3, timeout=5)
    joined = " ".join(seen["args"])
    assert "ytsearch3:omarchy" in joined
    assert "youtube.com/results" not in joined
    assert items[0]["raw"]["view_count"] == 5


def test_search_sort_views_reads_results_page_with_sp_cam(monkeypatch):
    seen = _fake_search_run(monkeypatch, [{"id": "abc", "title": "t", "view_count": 9}])
    items = _yt.YouTubeChannel()._ytdlp_search(query="omarchy", limit=4, sort="views", timeout=5)
    joined = " ".join(seen["args"])
    assert "youtube.com/results" in joined
    assert "sp=CAM" in joined
    assert "search_query=omarchy" in joined
    assert "ytsearch" not in joined
    # Count is capped via --playlist-end, not the ytsearch prefix.
    assert "--playlist-end" in seen["args"] and "4" in seen["args"]
    assert items[0]["raw"]["view_count"] == 9


def test_search_rejects_unknown_sort(monkeypatch):
    from agent_reach.runtime.dispatch import run_action

    monkeypatch.setattr(_yt, "_run_ytdlp", lambda *a, **k: pytest.fail("must not run"))
    out = run_action(_yt.YouTubeChannel(), "search", {"query": "x", "sort": "date"})
    assert out["ok"] is False
    assert out["error"]["code"] == "BAD_INPUT"
    assert "sort" in out["error"]["message"]
