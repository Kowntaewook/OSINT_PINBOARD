"""Account presence and person ownership remain separate decisions."""

from __future__ import annotations

from contextlib import contextmanager
from types import SimpleNamespace

import httpx
import pytest
from fastapi.testclient import TestClient

from osint_pinboard.account_discovery import (_check_result, _public_page_check,
                                             check_public_accounts, handle_variants)
from osint_pinboard.api import create_app


def test_handle_preview_is_bounded_and_local():
    assert handle_variants("Jane Doe") == [
        "janedoe", "jane.doe", "jane_doe", "jdoe", "janed", "doejane"]
    assert handle_variants("홍 길동") == []
    with pytest.raises(ValueError):
        handle_variants("https://example.com")


def test_site_result_distinguishes_absence_block_and_unknown():
    def row(state, code=200, url="https://www.instagram.com/janedoe/", reason=""):
        return {"status": SimpleNamespace(status=SimpleNamespace(name=state), context=reason, error=None),
                "http_status": code, "url_user": url}

    assert _check_result("janedoe", "Instagram", row("CLAIMED"))["status"] == "found"
    assert _check_result("janedoe", "Instagram", row("AVAILABLE", 404))["status"] == "unknown"
    assert _check_result("janedoe", "GitHub", row("AVAILABLE", 404, url="https://github.com/janedoe"))["status"] == "not_found"
    assert _check_result("janedoe", "Instagram", row("UNKNOWN", 403))["status"] == "blocked"
    assert _check_result("janedoe", "Instagram", row("AVAILABLE", 200, reason="captcha required"))["status"] == "blocked"
    assert _check_result("janedoe", "Instagram", row("UNKNOWN", 503))["status"] == "unknown"
    assert _check_result("janedoe", "Instagram", row("AVAILABLE", 503))["status"] == "unknown"
    assert _check_result("janedoe", "Instagram", row("CLAIMED", url="https://evil.test/janedoe"))["status"] == "unknown"


@pytest.mark.parametrize("site,handle,url", [
    ("Instagram", "janedoe", "https://www.instagram.com/janedoe/"),
    ("Facebook", "janedoe", "https://www.facebook.com/janedoe"),
])
def test_public_page_only_confirms_exact_account_metadata(monkeypatch, site, handle, url):
    class FakeClient:
        def __init__(self, response): self.response = response
        def __enter__(self): return self
        def __exit__(self, *_): return None
        @contextmanager
        def stream(self, method, target):
            assert method == "GET" and target == url
            yield self.response

    def fake_client(html, status=200, headers=None):
        response = httpx.Response(status, text=html, headers=headers or {"content-type": "text/html"},
                                  request=httpx.Request("GET", url))
        monkeypatch.setattr("osint_pinboard.account_discovery.httpx.Client",
                            lambda **kwargs: FakeClient(response))

    valid = f'<meta property="og:url" content="{url}"><link rel="canonical" href="{url}"><meta property="og:title" content="Jane Doe">'
    fake_client(valid)
    assert _public_page_check(handle, site)["status"] == "found"
    fake_client('<title>Generic login page</title>')
    assert _public_page_check(handle, site)["status"] == "unknown"
    fake_client(valid.replace(url, "https://evil.test/janedoe"))
    assert _public_page_check(handle, site)["status"] == "unknown"
    fake_client(valid, status=403)
    assert _public_page_check(handle, site)["status"] == "blocked"
    fake_client(valid, status=302, headers={"location": "https://www.facebook.com/login/", "content-type": "text/html"})
    assert _public_page_check(handle, site)["status"] == "unknown"


def test_instagram_facebook_checks_work_without_maigret(monkeypatch):
    monkeypatch.setattr("osint_pinboard.account_discovery.maigret_available", lambda: False)
    monkeypatch.setattr("osint_pinboard.account_discovery._public_page_check",
                        lambda handle, site: {"handle": handle, "site": site, "status": "unknown"})
    assert len(check_public_accounts(["janedoe"], ["Instagram", "Facebook"])) == 2
    with pytest.raises(RuntimeError, match="accounts extra"):
        check_public_accounts(["janedoe"], ["GitHub"])


def test_public_page_checks_remain_available_without_maigret(tmp_path, monkeypatch):
    monkeypatch.setattr("osint_pinboard.service.maigret_available", lambda: False)
    monkeypatch.setattr("osint_pinboard.service.check_public_accounts", lambda handles, sites: [
        {"handle": handles[0], "site": "Instagram", "status": "found",
         "profile_url": "https://www.instagram.com/janedoe/", "http_status": 200,
         "reason": "Exact public page metadata"}])
    app = create_app(tmp_path)
    with TestClient(app) as client:
        client.headers["Authorization"] = f"Bearer {app.state.board.api_token}"
        capabilities = client.get("/api/capabilities").json()
        assert capabilities["account_checks"] is True and capabilities["maigret_accounts"] is False
        case_id = client.post("/api/cases", json={"title": "Public profile"}).json()["id"]
        result = client.post(f"/api/cases/{case_id}/account-checks", json={
            "name": "Jane Doe", "handles": ["janedoe"], "sites": ["Instagram"]})
        assert result.status_code == 200 and result.json()["counts"]["found"] == 1
        assert client.post(f"/api/cases/{case_id}/account-checks", json={
            "name": "Jane Doe", "handles": ["janedoe"], "sites": ["GitHub"]}).status_code == 503


def test_account_checks_and_manual_import_are_unreviewed_name_leads(tmp_path, monkeypatch):
    monkeypatch.setattr("osint_pinboard.service.maigret_available", lambda: True)
    monkeypatch.setattr("osint_pinboard.service.check_public_accounts", lambda handles, sites: [
        {"handle": "janedoe", "site": "Instagram", "status": "found",
         "profile_url": "https://www.instagram.com/janedoe/", "http_status": 200, "reason": "claimed"},
        {"handle": "jdoe", "site": "Instagram", "status": "blocked",
         "profile_url": None, "http_status": 429, "reason": "rate limited"},
        {"handle": "janedoe", "site": "Facebook", "status": "unknown",
         "profile_url": None, "http_status": 404, "reason": "absence unverified"},
        {"handle": "jdoe", "site": "Facebook", "status": "unknown",
         "profile_url": None, "http_status": 503, "reason": "timeout"},
    ])
    app = create_app(tmp_path)
    with TestClient(app) as client:
        client.headers["Authorization"] = f"Bearer {app.state.board.api_token}"
        case_id = client.post("/api/cases", json={"title": "Account leads"}).json()["id"]
        preview = client.post("/api/account/handle-variants", json={"name": "Jane Doe"})
        assert preview.status_code == 200 and preview.json()["handles"][0] == "janedoe"
        result = client.post(f"/api/cases/{case_id}/account-checks", json={
            "name": "Jane Doe", "handles": ["janedoe", "jdoe"],
            "sites": ["Instagram", "Facebook"]})
        assert result.status_code == 200
        assert result.json()["counts"] == {"found": 1, "not_found": 0, "blocked": 1, "unknown": 2}
        snapshot = client.get(f"/api/cases/{case_id}").json()
        assert len(snapshot["account_checks"]) == 4
        assert {row["status"] for row in snapshot["account_checks"]} == {
            "found", "blocked", "unknown"}
        subject = result.json()["subject"]
        profiles = [row for row in snapshot["entities"] if row["type"] == "profile"]
        assert len(profiles) == 1 and profiles[0]["review_status"] == "unreviewed"
        assert snapshot["links"][0]["relation"] == "possible_profile_name_match"
        assert snapshot["links"][0]["source_id"] == subject["id"]
        assert snapshot["person_records"] == [] and snapshot["profile_matches"] == []

        imported = client.post(f"/api/cases/{case_id}/public-profiles/import", json={
            "name": "Jane Doe", "profile_url": "https://x.com/jane_doe",
            "source_url": "https://x.com/search?q=Jane%20Doe&f=user",
            "note": "Visible account card in the platform search results"})
        assert imported.status_code == 201
        assert imported.json()["subject"]["id"] == subject["id"]
        snapshot = client.get(f"/api/cases/{case_id}").json()
        assert len([row for row in snapshot["links"] if row["source_id"] == subject["id"]]) == 2
        assert snapshot["profile_matches"] == []
        assert any(ob["data"].get("match_basis") == "manual_profile_import" and
                   ob["data"].get("identity_verified") is False for ob in snapshot["observations"])
        assert client.post(f"/api/cases/{case_id}/public-profiles/import", json={
            "name": "Jane Doe", "profile_url": "https://x.com/jane_doe/status/123",
            "source_url": "https://x.com/search?q=Jane%20Doe&f=user",
            "note": "Visible account card in the platform search results"}).status_code == 422


def test_editing_confirmed_profile_evidence_resets_ownership_review(tmp_path):
    app = create_app(tmp_path)
    with TestClient(app) as client:
        client.headers["Authorization"] = f"Bearer {app.state.board.api_token}"
        case_id = client.post("/api/cases", json={"title": "Review"}).json()["id"]
        person = client.post(f"/api/cases/{case_id}/people", json={
            "display_name": "Jane Doe", "distinguishing_details": "Researcher"}).json()
        profile = client.post(f"/api/cases/{case_id}/entities", json={
            "type": "profile", "value": "https://x.com/jane_doe"}).json()
        match = client.post(f"/api/people/{person['id']}/profile-matches", json={
            "profile_id": profile["id"], "evidence": "Official staff biography"}).json()
        confirmed = client.patch(f"/api/profile-matches/{match['id']}", json={
            "review_status": "confirmed"}).json()
        assert confirmed["review_status"] == "confirmed"
        changed = client.patch(f"/api/profile-matches/{match['id']}", json={
            "evidence": "New, unreviewed website claim"}).json()
        assert changed["review_status"] == "unreviewed"
        assert client.patch(f"/api/profile-matches/{match['id']}", json={
            "evidence": "Another website claim", "review_status": "confirmed"}).status_code == 422
