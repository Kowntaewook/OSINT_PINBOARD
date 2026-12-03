"""Public web-index account leads stay separate from identity decisions."""

from __future__ import annotations

import sys
import types

from osint_pinboard import providers
from osint_pinboard.service import Pinboard


def test_indexed_profile_url_rejects_posts_and_lookalike_hosts():
    parse = providers._indexed_profile_url
    assert parse("https://x.com/jane_doe", "X") == ("https://x.com/jane_doe", "jane_doe")
    assert parse("https://www.instagram.com/jane.doe/", "Instagram") == (
        "https://www.instagram.com/jane.doe/", "jane.doe")
    assert parse("https://www.facebook.com/profile.php?id=123456", "Facebook") == (
        "https://www.facebook.com/profile.php?id=123456", "123456")
    assert parse("https://www.facebook.com/people/Jane-Doe/123456/", "Facebook") == (
        "https://www.facebook.com/people/Jane-Doe/123456/", "123456")
    for url, platform in [
        ("https://x.com.evil.test/jane_doe", "X"),
        ("https://x.com/jane_doe/status/123", "X"),
        ("https://www.instagram.com/p/abc123", "Instagram"),
        ("https://www.facebook.com/groups/janedoe", "Facebook"),
        ("http://x.com/jane_doe", "X"),
        ("https://x.com:99999/jane_doe", "X"),
    ]:
        assert parse(url, platform) is None


def test_indexed_social_search_filters_page_titles_and_saves_unreviewed_leads(tmp_path, monkeypatch):
    pages = {
        "x.com": [
            {"title": "Jane Doe (@jane_doe) / X", "href": "https://x.com/jane_doe", "body": "Public profile"},
            {"title": "Jane Doe posted", "href": "https://x.com/jane_doe/status/123"},
            {"title": "Jane Doe impersonation", "href": "https://x.com.evil.test/jane_doe"},
        ],
        "instagram.com": [
            {"title": "Jane Doe (@jane.doe) • Instagram", "href": "https://www.instagram.com/jane.doe/"},
            {"title": "Another Person • Instagram", "href": "https://www.instagram.com/other/"},
        ],
        "facebook.com": [
            {"title": "Jane Doe | Facebook", "href": "https://www.facebook.com/profile.php?id=123456"},
        ],
    }

    class FakeDDGS:
        def __init__(self, **kwargs):
            assert kwargs["timeout"] == 8

        def text(self, query, **kwargs):
            assert kwargs["max_results"] == 10 and '"Jane Doe"' in query
            assert kwargs["backend"] == "yahoo" and kwargs["region"] == "wt-wt"
            return pages[query.split("site:", 1)[1].split(" ", 1)[0]]

    monkeypatch.setattr(providers, "indexed_social_available", lambda: True)
    monkeypatch.setitem(sys.modules, "ddgs", types.SimpleNamespace(DDGS=FakeDDGS))
    board = Pinboard(tmp_path)
    try:
        case = board.store.create_case("People", "")
        result = board.lookup(case["id"], "Jane Doe", "person",
                              ["x_web_people", "instagram_web_people", "facebook_web_people"])
        assert {name: value["saved"] for name, value in result["sources"].items()} == {
            "x_web_people": 1, "instagram_web_people": 1, "facebook_web_people": 1}
        snapshot = board.snapshot(case["id"])
        profiles = [entity for entity in snapshot["entities"] if entity["type"] == "profile"]
        assert len(profiles) == 3
        assert all(profile["review_status"] == "unreviewed" for profile in profiles)
        assert all(link["relation"] == "possible_profile_name_match" for link in snapshot["links"])
        assert all(ob["data"].get("match_basis") == "indexed_title_name"
                   and ob["data"].get("identity_verified") is False
                   for ob in snapshot["observations"] if ob["source"] == "Web index (DDGS)")
    finally:
        board.close()


def test_indexed_social_retries_another_engine_after_timeout(monkeypatch):
    calls = []

    class FakeDDGS:
        def __init__(self, **kwargs):
            assert kwargs["timeout"] == 8

        def text(self, query, **kwargs):
            calls.append((kwargs["backend"], kwargs["region"]))
            if kwargs["backend"] == "yahoo":
                raise TimeoutError("index unavailable")
            return [{"title": "장준민 (@example) / X", "href": "https://x.com/example"}]

    monkeypatch.setattr(providers, "indexed_social_available", lambda: True)
    monkeypatch.setitem(sys.modules, "ddgs", types.SimpleNamespace(DDGS=FakeDDGS))
    result = providers.indexed_social_people("장준민", "X")
    assert result.status == "ok" and len(result.findings) == 1
    assert calls == [("yahoo", "kr-kr"), ("yahoo", "wt-wt"),
                     ("auto", "kr-kr")]
