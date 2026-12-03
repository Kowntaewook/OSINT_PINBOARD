"""Account presence and person ownership remain separate decisions."""

from __future__ import annotations

from types import SimpleNamespace

import pytest
from fastapi.testclient import TestClient

from osint_pinboard.account_discovery import _check_result, handle_variants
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
    assert _check_result("janedoe", "Instagram", row("AVAILABLE", 404))["status"] == "not_found"
    assert _check_result("janedoe", "Instagram", row("UNKNOWN", 403))["status"] == "blocked"
    assert _check_result("janedoe", "Instagram", row("AVAILABLE", 200, reason="captcha required"))["status"] == "blocked"
    assert _check_result("janedoe", "Instagram", row("UNKNOWN", 503))["status"] == "unknown"
    assert _check_result("janedoe", "Instagram", row("AVAILABLE", 503))["status"] == "unknown"
    assert _check_result("janedoe", "Instagram", row("CLAIMED", url="https://evil.test/janedoe"))["status"] == "unknown"


def test_account_checks_and_manual_import_are_unreviewed_name_leads(tmp_path, monkeypatch):
    monkeypatch.setattr("osint_pinboard.service.maigret_available", lambda: True)
    monkeypatch.setattr("osint_pinboard.service.check_public_accounts", lambda handles, sites: [
        {"handle": "janedoe", "site": "Instagram", "status": "found",
         "profile_url": "https://www.instagram.com/janedoe/", "http_status": 200, "reason": "claimed"},
        {"handle": "jdoe", "site": "Instagram", "status": "blocked",
         "profile_url": None, "http_status": 429, "reason": "rate limited"},
        {"handle": "janedoe", "site": "Facebook", "status": "not_found",
         "profile_url": None, "http_status": 404, "reason": "available"},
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
        assert result.json()["counts"] == {"found": 1, "not_found": 1, "blocked": 1, "unknown": 1}
        snapshot = client.get(f"/api/cases/{case_id}").json()
        assert len(snapshot["account_checks"]) == 4
        assert {row["status"] for row in snapshot["account_checks"]} == {
            "found", "not_found", "blocked", "unknown"}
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
