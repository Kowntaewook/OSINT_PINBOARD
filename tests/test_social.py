import sqlite3

from fastapi.testclient import TestClient

from osint_pinboard import social
from osint_pinboard.api import create_app
from osint_pinboard.db import Store


DID = "did:plc:alice123"
URI = f"at://{DID}/app.bsky.feed.post/abc123"


def _item(text, *, did=DID, uri=URI, reason=None):
    item = {"post": {"uri": uri, "author": {"did": did, "handle": "alice.bsky.social"},
                     "record": {"text": text, "createdAt": "2026-07-12T12:00:00Z"}}}
    if reason:
        item["reason"] = reason
    return item


def test_author_feed_scan_keeps_only_own_source_posts_and_local_phrase(monkeypatch):
    urls = []

    def fake_fetch(url, **_kwargs):
        urls.append(url)
        if "getProfile" in url:
            return {"did": DID, "handle": "alice.bsky.social"}
        return {"feed": [_item("My friend Bob works at the cafe"),
                         _item("My friend Bob works at the cafe"),
                         _item("Bob", reason={"$type": "app.bsky.feed.defs#reasonRepost"}),
                         _item("Bob", did="did:plc:other", uri="at://did:plc:other/app.bsky.feed.post/x"),
                         _item("Bobby is here", uri=f"at://{DID}/app.bsky.feed.post/other")]}

    monkeypatch.setattr(social, "fetch_json", fake_fetch)
    result = social.scan_bluesky_author("@alice.bsky.social", "Bob")
    assert result["fetched"] == 5 and result["scanned"] == 2
    assert len(result["suggestions"]) == 1
    assert result["suggestions"][0]["language_hint"] == "post contains friend wording"
    assert result["suggestions"][0]["post_url"] == f"https://bsky.app/profile/{DID}/post/abc123"
    assert "Bob" not in urls[0] + urls[1]
    assert "actor=did%3Aplc%3Aalice123" in urls[1]


def test_social_suggestions_remain_separate_and_rescans_preserve_review(tmp_path, monkeypatch):
    def fake_fetch(url, **_kwargs):
        return {"did": DID} if "getProfile" in url else {"feed": [_item("Bob was mentioned here")]}

    monkeypatch.setattr(social, "fetch_json", fake_fetch)
    app = create_app(tmp_path)
    with TestClient(app) as client:
        client.headers["Authorization"] = f"Bearer {app.state.board.api_token}"
        case_id = client.post("/api/cases", json={"title": "Public post scan"}).json()["id"]
        body = {"handle": "alice.bsky.social", "query_term": "Bob", "limit": 5}
        first = client.post(f"/api/cases/{case_id}/social/scan", json=body)
        assert first.status_code == 200 and first.json()["saved"] == 1
        suggestion = first.json()["suggestions"][0]
        snapshot = client.get(f"/api/cases/{case_id}").json()
        assert snapshot["relationship_claims"] == [] and len(snapshot["social_suggestions"]) == 1
        source_person = client.post(f"/api/cases/{case_id}/people", json={
            "display_name": "Alice", "distinguishing_details": "Account attribution under review"}).json()
        target_person = client.post(f"/api/cases/{case_id}/people", json={
            "display_name": "Bob", "distinguishing_details": "Mentioned person"}).json()
        claim_body = {"relation": "mentioned_with", "target_person_id": target_person["id"],
                      "source_excerpt": suggestion["excerpt"], "source_url": suggestion["post_url"],
                      "source_suggestion_id": suggestion["id"]}
        assert client.post(f"/api/people/{source_person['id']}/relationship-claims",
                           json=claim_body).status_code == 422
        claim_response = client.post(f"/api/people/{source_person['id']}/relationship-claims",
            json={**claim_body, "account_identity_evidence": "Independent biography links this DID to Alice"})
        assert claim_response.status_code == 201, claim_response.text
        claim = claim_response.json()
        assert claim["source_account_did"] == DID and claim["source_suggestion_id"] == suggestion["id"]
        assert claim["account_identity_evidence"].startswith("Independent biography")
        assert client.patch(f"/api/relationship-claims/{claim['id']}", json={
            "source_url": "https://example.org/other"}).status_code == 422
        assert client.patch(f"/api/social-suggestions/{suggestion['id']}/review",
                            json={"status": "confirmed"}).status_code == 422
        assert client.patch(f"/api/social-suggestions/{suggestion['id']}/review",
                            json={"status": "dismissed"}).json()["review_status"] == "dismissed"
        second = client.post(f"/api/cases/{case_id}/social/scan", json=body)
        assert second.json()["saved"] == 0 and second.json()["matched"] == 1
        assert second.json()["suggestions"][0]["id"] == suggestion["id"]
        assert second.json()["suggestions"][0]["review_status"] == "dismissed"
        variant = client.post(f"/api/cases/{case_id}/social/scan", json={**body, "query_term": "bob"})
        assert variant.json()["saved"] == 0 and variant.json()["suggestions"][0]["id"] == suggestion["id"]
        assert len(client.get(f"/api/cases/{case_id}").json()["social_suggestions"]) == 1


def test_social_scan_rejects_unbounded_or_invalid_input_without_request(monkeypatch):
    monkeypatch.setattr(social, "fetch_json", lambda *_args, **_kwargs: (_ for _ in ()).throw(AssertionError("unexpected request")))
    for args in [("bad_handle!", "Bob", 5), ("alice.bsky.social", "?", 5),
                 ("alice.bsky.social", "Bob", 51)]:
        try:
            social.scan_bluesky_author(*args)
        except ValueError:
            pass
        else:
            raise AssertionError(f"Invalid social scan accepted: {args}")


def test_korean_name_with_attached_particle_matches():
    assert social._match_phrase("김민수씨가 식당에서 일합니다", "김민수")
    assert not social._match_phrase("Bobby is here", "Bob")


def test_existing_relationship_table_gets_source_account_columns(tmp_path):
    with sqlite3.connect(tmp_path / "pinboard.sqlite3") as db:
        db.execute("""CREATE TABLE relationship_claims (
            id TEXT PRIMARY KEY, case_id TEXT NOT NULL, source_person_id TEXT NOT NULL,
            target_person_id TEXT, target_entity_id TEXT, relation TEXT NOT NULL,
            source_excerpt TEXT NOT NULL, source_url TEXT NOT NULL, source_date TEXT,
            review_status TEXT NOT NULL DEFAULT 'unreviewed', captured_at TEXT NOT NULL,
            updated_at TEXT NOT NULL)""")
    store = Store(tmp_path)
    try:
        columns = {row["name"] for row in store.conn.execute("PRAGMA table_info(relationship_claims)")}
        assert {"source_suggestion_id", "source_account_did", "source_account_handle",
                "account_identity_evidence"}.issubset(columns)
    finally:
        store.close()
