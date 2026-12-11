# -*- coding: utf-8 -*-
"""Twitter/X channel: OpenCLI row mapping and interaction-count fields.

X is not logged in on this machine, so these tests stub OpenCLI's parsed JSON
instead of hitting the browser. The row field names below mirror OpenCLI's own
`clis/twitter/search.js` / `tweets.js` (`likes`, `retweets`, `replies`), so a
change in OpenCLI's output shape shows up here.
"""

import pytest

from agent_reach.channels import twitter
from agent_reach.runtime.result import ReachError


def _search_rows():
    """One `opencli twitter search -f json` payload, in OpenCLI's real shape."""
    return {
        "ok": True,
        "data": [
            {
                "id": "111",
                "author": "someone",
                "bio": "",
                "text": "hello world",
                "created_at": "Mon Jan 01 00:00:00 +0000 2024",
                "likes": 42,
                "views": "1000",
                "url": "https://x.com/i/status/111",
            }
        ],
    }


def test_search_query_is_passed_verbatim(monkeypatch):
    seen = {}

    def fake_call(site, args, *, timeout, login_hint=""):
        seen["site"] = site
        seen["args"] = list(args)
        return _search_rows()

    monkeypatch.setattr(twitter, "opencli_call", fake_call)
    twitter.TwitterChannel()._opencli_search(query="openai min_faves:100", limit=5, timeout=5)
    assert seen["site"] == "twitter"
    # The whole query, including the operator, stays one argv element.
    assert seen["args"][:2] == ["search", "openai min_faves:100"]


def test_search_exposes_like_count_from_opencli(monkeypatch):
    monkeypatch.setattr(twitter, "opencli_call", lambda *a, **k: _search_rows())
    items = twitter.TwitterChannel()._opencli_search(query="openai", limit=5, timeout=5)
    raw = items[0]["raw"]
    assert raw["like_count"] == 42
    # OpenCLI's search row has no retweets/replies, so those keys are absent.
    assert "retweet_count" not in raw
    assert "reply_count" not in raw


def test_tweets_exposes_like_retweet_and_reply_counts(monkeypatch):
    rows = {
        "ok": True,
        "data": [
            {
                "id": "222",
                "author": "someone",
                "created_at": "Mon Jan 01 00:00:00 +0000 2024",
                "text": "a tweet",
                "likes": 7,
                "retweets": 3,
                "replies": 2,
                "views": 500,
                "url": "https://x.com/i/status/222",
            }
        ],
    }
    monkeypatch.setattr(twitter, "opencli_call", lambda *a, **k: rows)
    items = twitter.TwitterChannel()._opencli_tweets(username="someone", limit=5, timeout=5)
    raw = items[0]["raw"]
    assert raw["like_count"] == 7
    assert raw["retweet_count"] == 3
    assert raw["reply_count"] == 2


def test_missing_counts_are_not_faked_as_zero(monkeypatch):
    rows = {"ok": True, "data": [{"id": "333", "author": "x", "text": "t", "likes": None}]}
    monkeypatch.setattr(twitter, "opencli_call", lambda *a, **k: rows)
    items = twitter.TwitterChannel()._opencli_search(query="x", limit=5, timeout=5)
    raw = items[0]["raw"]
    assert "like_count" not in raw
    assert "retweet_count" not in raw
    assert "reply_count" not in raw


def test_empty_opencli_result_is_upstream_broken(monkeypatch):
    monkeypatch.setattr(twitter, "opencli_call", lambda *a, **k: {"ok": True, "data": []})
    with pytest.raises(ReachError) as exc:
        twitter.TwitterChannel()._opencli_search(query="x", limit=5, timeout=5)
    assert exc.value.code == "UPSTREAM_BROKEN"
