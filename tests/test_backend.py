from __future__ import annotations

import io
import json
import math
import re
import sqlite3
import stat
import shutil
import subprocess
import sys
import types
import zipfile
from pathlib import Path

import pytest
import httpx
from fastapi.testclient import TestClient
from PIL import Image

from osint_pinboard.api import create_app
from osint_pinboard.cli import main
from osint_pinboard.db import DB_SCHEMA_VERSION, Store
from osint_pinboard import providers
from osint_pinboard.geo_worker import oriented_input, unique_candidates
from osint_pinboard.photos import (_coordinate, _exiftool_metadata,
                                   geoclip_available, predict_locations)
from osint_pinboard.photos import PhotoAnalysis
from osint_pinboard.plonk_model import (CFG as PLONK_CFG, DIFF_PLONK_VERSION,
                                       ENCODER as PLONK_ENCODER, ENCODER_REVISION,
                                       MODEL as PLONK_MODEL, MODEL_REVISION,
                                       seed_for_photo_sha256)
from osint_pinboard.providers import PROVIDERS
from osint_pinboard.subjects import normalize
from osint_pinboard.types import Finding, LookupResult
from osint_pinboard.visual import MODEL_ID, build_clues, inspect_visual, named_visual_phrase


def jpeg() -> bytes:
    image = Image.new("RGB", (128, 96), (210, 220, 230))
    buffer = io.BytesIO()
    image.save(buffer, format="JPEG")
    return buffer.getvalue()


def test_partial_gps_never_defaults_to_north_or_east():
    dms = (37, 33, 59)
    assert _coordinate(dms, None, "N", "S") is None
    assert _coordinate(dms, "W", "N", "S") is None
    assert _coordinate(dms, "S", "N", "S") < 0


@pytest.mark.skipif(shutil.which("exiftool") is None, reason="ExifTool not installed")
def test_exiftool_applies_south_west_refs_and_rejects_missing_refs(tmp_path):
    image = tmp_path / "hemisphere.jpg"
    image.write_bytes(jpeg())
    subprocess.run(["exiftool", "-overwrite_original", "-GPSLatitude=37.5665",
                    "-GPSLongitude=126.9780", str(image)], check=True, capture_output=True)
    assert _exiftool_metadata(image)[1] is None
    subprocess.run(["exiftool", "-overwrite_original", "-GPSLatitudeRef=S",
                    "-GPSLongitudeRef=W", str(image)], check=True, capture_output=True)
    assert _exiftool_metadata(image)[1] == pytest.approx((-37.5665, -126.978))


def test_geoclip_input_respects_exif_orientation(tmp_path):
    source = tmp_path / "rotated.jpg"
    exif = Image.Exif()
    exif[274] = 6
    Image.new("RGB", (120, 80), "#606060").save(source, exif=exif)
    with oriented_input(str(source)) as path:
        with Image.open(path) as upright:
            assert upright.size == (80, 120)
            assert upright.getexif().get(274) is None
    assert not Path(path).exists()


def fake_plonk_result(latitude: float, longitude: float, seed: int,
                      support: int = 3, index: int = 0) -> dict:
    return {"candidates": [{"latitude": latitude, "longitude": longitude,
                            "sample_support": support, "sample_index": index}],
            "samples": [[latitude, longitude] for _ in range(32)], "seed": seed,
            "model": PLONK_MODEL, "model_revision": MODEL_REVISION,
            "model_weight_sha256": "a" * 64, "encoder": PLONK_ENCODER,
            "encoder_revision": ENCODER_REVISION, "encoder_weight_sha256": "b" * 64,
            "sample_count": 32, "steps": 80, "cfg": PLONK_CFG,
            "diff_plonk_version": DIFF_PLONK_VERSION,
            "ranking_rule": "25-km neighborhood density"}


@pytest.fixture
def api(tmp_path):
    app = create_app(tmp_path)
    with TestClient(app) as client:
        token = app.state.board.api_token
        client.headers["Authorization"] = f"Bearer {token}"
        yield client, app


def test_browser_workspace_assets_are_served_without_api_token(api):
    client, _ = api
    public = {"Authorization": ""}
    index = client.get("/", headers=public)
    assert index.status_code == 200
    assert "OSINT Pinboard" in index.text
    script = re.search(r'src="(/assets/[^\"]+\.js)"', index.text)
    assert script is not None
    assert client.get(script.group(1), headers=public).status_code == 200
    texture = client.get("/earth-surface.webp", headers=public)
    assert texture.status_code == 200
    assert texture.headers["content-type"] == "image/webp"
    assert client.get("/earth-surface.jpg", headers=public, follow_redirects=False).status_code == 307
    assert client.get("/favicon.svg", headers=public).status_code == 200
    assert client.get("/api/cases", headers=public).status_code == 401


def test_case_evidence_review_and_auth(api, tmp_path):
    client, app = api
    assert client.get("/api/cases", headers={"Authorization": ""}).status_code == 401
    assert client.get("/api/health").json()["ok"] is True

    case = client.post("/api/cases", json={"title": "Example investigation"}).json()
    case_id = case["id"]
    first = client.post(f"/api/cases/{case_id}/entities",
                        json={"type": "domain", "value": "Example.org"}).json()
    second = client.post(f"/api/cases/{case_id}/entities",
                         json={"type": "ip", "value": "93.184.215.14"}).json()
    observation = client.post(f"/api/cases/{case_id}/entities/{first['id']}/observations",
                              json={"source": "manual", "claim": "Observed on a public page",
                                    "source_url": "https://example.org/"}).json()
    link = client.post(f"/api/cases/{case_id}/links",
                       json={"source_id": first["id"], "target_id": second["id"],
                             "relation": "observed_with"}).json()
    assert client.patch(f"/api/entities/{first['id']}/review",
                        json={"status": "confirmed"}).json()["review_status"] == "confirmed"
    snapshot = client.get(f"/api/cases/{case_id}").json()
    assert len(snapshot["entities"]) == 2
    assert observation["id"] in {row["id"] for row in snapshot["observations"]}
    assert link["id"] in {row["id"] for row in snapshot["links"]}
    assert client.delete(f"/api/links/{link['id']}").status_code == 200
    assert client.get("/api/cases/not-found").status_code == 404
    assert (tmp_path / "api_token").stat().st_mode & 0o077 == 0


def test_case_notes_reject_overlong_input_without_losing_saved_text(api):
    client, _ = api
    notes = "a" * 20000
    assert client.post("/api/cases", json={"title": "Too long", "notes": notes + "b"}).status_code == 422
    case = client.post("/api/cases", json={"title": "Notes", "notes": notes}).json()
    assert case["notes"] == notes
    response = client.patch(f"/api/cases/{case['id']}", json={"notes": notes + "b"})
    assert response.status_code == 422
    assert client.get(f"/api/cases/{case['id']}").json()["case"]["notes"] == notes


def test_case_and_photo_management_preserves_original_evidence(api, tmp_path):
    client, app = api
    case = client.post("/api/cases", json={"title": "Original case"}).json()
    case_id = case["id"]
    photo = client.post(f"/api/cases/{case_id}/photos",
                        files={"file": ("street.jpg", jpeg(), "image/jpeg")}).json()
    photo_id = photo["id"]
    original_digest = photo["sha256"]
    original_path = app.state.board.photo_path(photo_id)

    changed_case = client.patch(f"/api/cases/{case_id}",
                                json={"title": "Reviewed case", "notes": "Scope clarified"}).json()
    assert changed_case["title"] == "Reviewed case"
    changed_photo = client.patch(f"/api/photos/{photo_id}",
                                 json={"display_name": "East entrance", "notes": "Compare facade"}).json()
    assert (changed_photo["display_name"], changed_photo["notes"]) == ("East entrance", "Compare facade")
    assert changed_photo["original_name"] == "street.jpg"
    assert changed_photo["sha256"] == original_digest
    assert original_path.read_bytes() == jpeg()
    snapshot = client.get(f"/api/cases/{case_id}").json()
    assert snapshot["photos"][0]["display_name"] == "East entrance"
    assert next(item for item in snapshot["entities"] if item["id"] == photo["entity_id"])["label"] == "East entrance"
    assert client.patch(f"/api/photos/{photo_id}", json={"display_name": "   "}).status_code == 422
    assert client.patch(f"/api/photos/{photo_id}", json={"notes": "x" * 20001}).status_code == 422
    location = client.post(f"/api/photos/{photo_id}/locations",
                           json={"latitude": 37.5665, "longitude": 126.9780,
                                 "label": "Candidate"}).json()

    assert client.delete(f"/api/photos/{photo_id}").json() == {"ok": True}
    assert client.get(f"/api/photos/{photo_id}").status_code == 404
    assert not original_path.exists()
    after_delete = client.get(f"/api/cases/{case_id}").json()
    assert after_delete["photos"] == []
    assert location["id"] not in {item["id"] for item in after_delete["locations"]}
    next_photo = client.post(f"/api/cases/{case_id}/photos",
                             files={"file": ("second.jpg", jpeg(), "image/jpeg")}).json()
    next_path = app.state.board.photo_path(next_photo["id"])
    assert client.delete(f"/api/cases/{case_id}").json() == {"ok": True}
    assert client.get(f"/api/cases/{case_id}").status_code == 404
    assert not next_path.exists()


def test_existing_photo_rows_gain_editable_fields_on_open(tmp_path):
    database = tmp_path / "pinboard.sqlite3"
    with sqlite3.connect(database) as conn:
        conn.execute("""CREATE TABLE photos (
            id TEXT PRIMARY KEY, case_id TEXT NOT NULL, entity_id TEXT NOT NULL,
            original_name TEXT NOT NULL, stored_name TEXT NOT NULL, mime TEXT NOT NULL,
            size INTEGER NOT NULL, sha256 TEXT NOT NULL, metadata TEXT NOT NULL DEFAULT '{}',
            ocr_text TEXT NOT NULL DEFAULT '', ocr_status TEXT NOT NULL DEFAULT '',
            created_at TEXT NOT NULL, UNIQUE(case_id, sha256))""")
        conn.execute("INSERT INTO photos VALUES (?,?,?,?,?,?,?,?,?,?,?,?)",
                     ("legacy", "case", "entity", "old.jpg", "stored.jpg", "image/jpeg",
                      42, "digest", "{}", "", "", "2025-01-01"))
    store = Store(tmp_path)
    try:
        photo = store.get_photo("legacy")
        assert photo is not None
        assert photo["original_name"] == "old.jpg"
        assert photo["display_name"] == ""
        assert photo["notes"] == ""
        assert store.conn.execute("PRAGMA user_version").fetchone()[0] == DB_SCHEMA_VERSION
    finally:
        store.close()
    reopened = Store(tmp_path)
    try:
        assert reopened.get_photo("legacy")["original_name"] == "old.jpg"
    finally:
        reopened.close()


def test_newer_database_schema_is_not_opened_by_older_application(tmp_path):
    with sqlite3.connect(tmp_path / "pinboard.sqlite3") as db:
        db.execute("PRAGMA user_version=999")
    with pytest.raises(RuntimeError, match="newer than this application"):
        Store(tmp_path)


@pytest.mark.skipif(sys.platform == "win32", reason="POSIX file modes")
def test_existing_data_directory_and_database_are_private(tmp_path):
    from osint_pinboard.db import Store

    root = tmp_path / "existing-data"
    root.mkdir(mode=0o755)
    root.chmod(0o755)
    uploads = root / "uploads"
    uploads.mkdir(mode=0o755)
    uploads.chmod(0o755)
    store = Store(root)
    try:
        for directory in (root, uploads):
            assert stat.S_IMODE(directory.stat().st_mode) == 0o700
        database = root / "pinboard.sqlite3"
        for path in (database, root / "pinboard.sqlite3-wal", root / "pinboard.sqlite3-shm"):
            assert path.exists()
            assert stat.S_IMODE(path.stat().st_mode) == 0o600
    finally:
        store.close()
    database.chmod(0o644)
    store = Store(root)
    try:
        assert stat.S_IMODE(database.stat().st_mode) == 0o600
    finally:
        store.close()


def test_lookup_persists_source_and_run_without_network(api, monkeypatch):
    client, _ = api
    case_id = client.post("/api/cases", json={"title": "Lookup"}).json()["id"]

    def fake_source(domain):
        return LookupResult("fixture", "ok", "one result", (
            Finding("ip", "93.184.215.14", "Public IP", "resolves_to", "Fixture source",
                    "https://example.org/evidence", f"{domain} resolves to a public IP",
                    {"record_type": "A"}),
        ))

    monkeypatch.setitem(PROVIDERS, "fixture", ({"domain"}, fake_source))
    assert client.post(f"/api/cases/{case_id}/lookup",
                       json={"value": "no-network.example", "sources": []}).status_code == 422
    with pytest.raises(ValueError, match="source"):
        api[1].state.board.lookup(case_id, "no-network.example", sources=[])
    assert client.get(f"/api/cases/{case_id}").json()["entities"] == []
    result = client.post(f"/api/cases/{case_id}/lookup",
                         json={"value": "Example.org", "sources": ["fixture"]}).json()
    assert result["sources"]["fixture"]["saved"] == 1
    snapshot = client.get(f"/api/cases/{case_id}").json()
    assert len(snapshot["runs"]) == 1
    assert snapshot["runs"][0]["status"] == "ok"
    assert len(snapshot["links"]) == 1
    finding = next(row for row in snapshot["observations"] if row["source"] == "Fixture source")
    assert finding["source_url"] == "https://example.org/evidence"
    assert finding["captured_at"]
    assert client.post(f"/api/cases/{case_id}/lookup",
                       json={"value": "example.org", "sources": ["unknown"]}).status_code == 422
    assert client.post(f"/api/cases/{case_id}/lookup",
                       json={"value": "other.example", "sources": ["unknown"]}).status_code == 422
    assert len(client.get(f"/api/cases/{case_id}").json()["entities"]) == 2

    def failed_source(_):
        raise RuntimeError("Temporary upstream failure")

    monkeypatch.setitem(PROVIDERS, "failure", ({"domain"}, failed_source))
    failed = client.post(f"/api/cases/{case_id}/lookup",
                         json={"value": "example.org", "sources": ["failure"]}).json()
    assert failed["sources"]["failure"]["status"] == "error"
    assert any(run["provider"] == "failure" and run["status"] == "error"
               for run in client.get(f"/api/cases/{case_id}").json()["runs"])


def test_profiles_from_different_services_can_be_reviewed_separately(api, monkeypatch):
    client, _ = api
    case_id = client.post("/api/cases", json={"title": "Two profiles"}).json()["id"]

    def fake_fetch(url):
        if "api.github.com" in url:
            return {"login": "sameuser", "html_url": "https://github.com/sameuser"}
        return [{"username": "sameuser", "web_url": "https://gitlab.com/sameuser"}]

    monkeypatch.setattr(providers, "fetch_json", fake_fetch)
    result = client.post(f"/api/cases/{case_id}/lookup",
                         json={"value": "sameuser", "sources": ["github", "gitlab"]})
    assert result.status_code == 200
    snapshot = client.get(f"/api/cases/{case_id}").json()
    profiles = {item["value"]: item for item in snapshot["entities"] if item["type"] == "profile"}
    assert set(profiles) == {"https://github.com/sameuser", "https://gitlab.com/sameuser"}
    assert len(snapshot["links"]) == 2
    github_id = profiles["https://github.com/sameuser"]["id"]
    assert client.patch(f"/api/entities/{github_id}/review",
                        json={"status": "confirmed"}).status_code == 200
    current = client.get(f"/api/cases/{case_id}").json()
    statuses = {item["value"]: item["review_status"] for item in current["entities"] if item["type"] == "profile"}
    assert statuses == {"https://github.com/sameuser": "confirmed",
                        "https://gitlab.com/sameuser": "unreviewed"}


def test_person_lookup_keeps_name_matches_as_unreviewed_candidates(api, monkeypatch):
    client, _ = api
    case_id = client.post("/api/cases", json={"title": "People"}).json()["id"]

    def fake_fetch(url, **_kwargs):
        if "wbsearchentities" in url:
            return {"search": [
                {"id": "Q1", "label": "Ada Lovelace", "description": "mathematician"},
                {"id": "Q2", "label": "Ada Lovelace", "description": "organization"},
                {"id": "Q3", "label": "Ada Other", "description": "person"},
            ]}
        if "wbgetentities" in url:
            return {"entities": {
                "Q1": {"claims": {
                    "P31": [{"mainsnak": {"datavalue": {"value": {"id": "Q5"}}}}],
                    "P2002": [{"mainsnak": {"datavalue": {"value": "ada_x"}}}],
                    "P2003": [{"mainsnak": {"datavalue": {"value": "ada.ig"}}}],
                    "P2013": [{"mainsnak": {"datavalue": {"value": "ada.fb"}}}],
                    "P7085": [{"mainsnak": {"datavalue": {"value": "ada.tt"}}}],
                    "P6634": [{"mainsnak": {"datavalue": {"value": "ada-linkedin"}}}],
                }},
                "Q2": {"claims": {"P31": [{"mainsnak": {"datavalue": {"value": {"id": "Q43229"}}}}]}},
            }}
        if "api.openalex.org" in url:
            return {"results": [
                {"id": "https://openalex.org/A1", "display_name": "Ada Lovelace", "works_count": 2,
                 "last_known_institutions": [{"display_name": "Example University"}]},
                {"id": "https://openalex.org/A2", "display_name": "Ada Other"},
            ]}
        if "search/users" in url:
            return {"items": [{"login": "ada-example"}, {"login": "different"}]}
        if "app.bsky.actor.searchActors" in url:
            return {"actors": [
                {"handle": "ada.example.bsky.social", "displayName": "Ada Lovelace"},
                {"handle": "other.bsky.social", "displayName": "Other Person"},
            ]}
        if "users/ada-example" in url:
            return {"name": "Ada Lovelace", "public_repos": 3}
        if "users/different" in url:
            return {"name": "Someone Else"}
        raise AssertionError(url)

    monkeypatch.setattr(providers, "fetch_json", fake_fetch)
    result = client.post(f"/api/cases/{case_id}/lookup",
                         json={"value": "  Ada   Lovelace  ", "type": "person",
                               "sources": ["wikidata_people", "openalex_people", "github_people", "bluesky_people"]}).json()
    assert result["subject"]["value"] == "Ada Lovelace"
    assert {name: source["saved"] for name, source in result["sources"].items()} == {
        "wikidata_people": 6, "openalex_people": 1, "github_people": 1, "bluesky_people": 1}
    snapshot = client.get(f"/api/cases/{case_id}").json()
    profiles = [entity for entity in snapshot["entities"] if entity["type"] == "profile"]
    assert len(profiles) == 9
    assert {item["value"] for item in profiles} >= {
        "https://x.com/ada_x", "https://www.instagram.com/ada.ig/",
        "https://www.facebook.com/ada.fb", "https://www.tiktok.com/@ada.tt",
        "https://www.linkedin.com/in/ada-linkedin/",
        "https://bsky.app/profile/ada.example.bsky.social",
    }
    assert all(entity["review_status"] == "unreviewed" for entity in profiles)
    assert {link["relation"] for link in snapshot["links"]} == {"possible_profile_name_match"}
    assert all(ob["source_url"] and ob["data"]["identity_verified"] is False
               for ob in snapshot["observations"] if ob["source"] in {"Wikidata", "OpenAlex", "GitHub", "Bluesky"})
    assert normalize("person", "  Ada   Lovelace ") == ("Ada Lovelace", "ada lovelace")
    repeated = client.post(f"/api/cases/{case_id}/lookup",
                           json={"value": "Ada Lovelace", "type": "person",
                                 "sources": ["wikidata_people"]}).json()
    assert repeated["subject"]["id"] == result["subject"]["id"]
    assert client.post(f"/api/cases/{case_id}/lookup",
                       json={"value": "https://example.org", "type": "person"}).status_code == 422


def test_same_name_people_have_independent_profile_decisions(api, monkeypatch, tmp_path):
    client, app = api
    case_id = client.post("/api/cases", json={"title": "Namesakes"}).json()["id"]
    other_case = client.post("/api/cases", json={"title": "Other case"}).json()["id"]
    name_query = client.post(f"/api/cases/{case_id}/entities",
                             json={"type": "person", "value": "Alex Morgan"}).json()
    profile = client.post(f"/api/cases/{case_id}/entities",
                          json={"type": "profile", "value": "https://example.org/alex"}).json()
    other_profile = client.post(f"/api/cases/{other_case}/entities",
                                json={"type": "profile", "value": "https://example.org/other"}).json()
    lead = client.post(f"/api/cases/{case_id}/links", json={"source_id": name_query["id"],
                         "target_id": profile["id"], "relation": "possible_profile_name_match"}).json()
    first = client.post(f"/api/cases/{case_id}/people", json={
        "display_name": "Alex Morgan", "distinguishing_details": "University researcher"}).json()
    second = client.post(f"/api/cases/{case_id}/people", json={
        "display_name": "Alex Morgan", "distinguishing_details": "Local athlete"}).json()
    assert first["id"] != second["id"]
    assert first["normalized_name"] == second["normalized_name"] == "alex morgan"
    match_a = client.post(f"/api/people/{first['id']}/profile-matches", json={
        "profile_id": profile["id"], "evidence": "Official biography links this account",
        "source_url": "https://example.org/bio"}).json()
    match_b = client.post(f"/api/people/{second['id']}/profile-matches", json={
        "profile_id": profile["id"], "evidence": "Shared name only; ownership is unclear"}).json()
    assert match_a["review_status"] == match_b["review_status"] == "unreviewed"
    assert client.patch(f"/api/profile-matches/{match_a['id']}",
                        json={"review_status": "confirmed"}).json()["review_status"] == "confirmed"
    assert client.patch(f"/api/profile-matches/{match_b['id']}",
                        json={"review_status": "rejected"}).json()["review_status"] == "rejected"
    assert client.post(f"/api/people/{first['id']}/profile-matches", json={
        "profile_id": profile["id"], "evidence": "Another note"}).status_code == 422
    assert app.state.board.store.get_profile_match(match_a["id"])["evidence"] == "Official biography links this account"
    assert client.post(f"/api/people/{first['id']}/profile-matches", json={
        "profile_id": other_profile["id"], "evidence": "Wrong case"}).status_code == 404
    assert client.post(f"/api/people/{first['id']}/profile-matches", json={
        "profile_id": name_query["id"], "evidence": "Wrong type"}).status_code == 422
    assert client.post(f"/api/people/{first['id']}/profile-matches", json={
        "profile_id": profile["id"], "evidence": ""}).status_code == 422
    assert client.patch(f"/api/profile-matches/{match_a['id']}",
                        json={"source_url": "javascript:alert(1)"}).status_code == 422

    monkeypatch.setitem(PROVIDERS, "wikidata_people", ({"person"}, lambda _name: LookupResult(
        "wikidata_people", "ok", "No new candidates", [])))
    repeated = client.post(f"/api/cases/{case_id}/lookup", json={
        "value": "Alex Morgan", "type": "person", "sources": ["wikidata_people"]}).json()
    assert repeated["subject"]["id"] == name_query["id"]
    snapshot = client.get(f"/api/cases/{case_id}").json()
    assert snapshot["schema_version"] == 6
    assert len(snapshot["person_records"]) == 2
    assert {item["review_status"] for item in snapshot["profile_matches"]} == {"confirmed", "rejected"}
    assert next(item for item in snapshot["entities"] if item["id"] == profile["id"])["review_status"] == "unreviewed"
    assert any(item["id"] == lead["id"] for item in snapshot["links"])
    bundle = tmp_path / "namesakes.zip"
    app.state.board.export_bundle(case_id, bundle)
    with zipfile.ZipFile(bundle) as archive:
        exported = json.loads(archive.read("manifest.json"))
    assert len(exported["person_records"]) == len(exported["profile_matches"]) == 2

    changed = client.patch(f"/api/people/{first['id']}", json={
        "distinguishing_details": "Researcher, different city"}).json()
    assert changed["distinguishing_details"] == "Researcher, different city"
    assert client.delete(f"/api/people/{first['id']}").json() == {"ok": True}
    remaining = client.get(f"/api/cases/{case_id}").json()
    assert len(remaining["person_records"]) == len(remaining["profile_matches"]) == 1
    assert any(item["id"] == profile["id"] for item in remaining["entities"])
    assert any(item["id"] == lead["id"] for item in remaining["links"])
    assert client.delete(f"/api/profile-matches/{match_b['id']}").json() == {"ok": True}
    assert client.get(f"/api/cases/{case_id}").json()["profile_matches"] == []
    assert client.delete(f"/api/entities/{name_query['id']}").json() == {"ok": True}
    assert client.get(f"/api/cases/{case_id}").json()["person_records"][0]["id"] == second["id"]


def test_person_records_survive_reopening_existing_case(tmp_path):
    store = Store(tmp_path)
    case = store.create_case("Existing")
    profile = store.upsert_entity(case["id"], "profile", "https://example.org/user", "https://example.org/user")
    person = store.create_person_record(case["id"], "Alex Morgan", "Person A")
    match = store.add_profile_match(person["id"], profile["id"], "Public biography")
    store.close()
    reopened = Store(tmp_path)
    try:
        snapshot = reopened.snapshot(case["id"])
        assert snapshot["person_records"][0]["id"] == person["id"]
        assert snapshot["profile_matches"][0]["id"] == match["id"]
    finally:
        reopened.close()


def test_bluesky_handle_lookup_requires_an_exact_public_profile(api, monkeypatch):
    client, _ = api
    case_id = client.post("/api/cases", json={"title": "Social handle"}).json()["id"]
    monkeypatch.setattr(providers, "fetch_json", lambda url, **_kwargs: {
        "handle": "example.bsky.social", "displayName": "Example Account",
    } if "actor=example.bsky.social" in url else None)
    result = client.post(f"/api/cases/{case_id}/lookup",
                         json={"value": "example", "type": "username",
                               "sources": ["bluesky_username"]}).json()
    assert result["sources"]["bluesky_username"]["saved"] == 1
    snapshot = client.get(f"/api/cases/{case_id}").json()
    assert any(item["value"] == "https://bsky.app/profile/example.bsky.social"
               and item["review_status"] == "unreviewed" for item in snapshot["entities"])
    assert any(item["source"] == "Bluesky" and item["data"]["identity_verified"] is False
               for item in snapshot["observations"])
    assert client.post(f"/api/cases/{case_id}/lookup",
                       json={"value": "missing", "type": "username",
                             "sources": ["bluesky_username"]}).json()["sources"]["bluesky_username"]["saved"] == 0


def test_long_bluesky_handle_is_accepted_as_an_explicit_username(api, monkeypatch):
    client, _ = api
    case_id = client.post("/api/cases", json={"title": "Custom handle"}).json()["id"]
    handle = f"{'a' * 50}.example.org"
    monkeypatch.setattr(providers, "fetch_json", lambda url, **_kwargs: {
        "handle": handle, "displayName": "Example Account",
    } if f"actor={handle}" in url else None)
    result = client.post(f"/api/cases/{case_id}/lookup",
                         json={"value": handle, "type": "username",
                               "sources": ["bluesky_username"]})
    assert result.status_code == 200
    assert result.json()["sources"]["bluesky_username"]["saved"] == 1
    assert normalize("username", handle)[0] == handle


def test_email_local_part_case_is_preserved(api):
    client, _ = api
    case_id = client.post("/api/cases", json={"title": "Email identity"}).json()["id"]
    for value in ("Smith@Example.org", "smith@example.org"):
        response = client.post(f"/api/cases/{case_id}/entities", json={"type": "email", "value": value})
        assert response.status_code == 201
    values = {item["value"] for item in client.get(f"/api/cases/{case_id}").json()["entities"]}
    assert values == {"Smith@example.org", "smith@example.org"}


def test_cloudflare_dns_uses_documented_accept_header(monkeypatch):
    observed = []
    original_client = httpx.Client

    def respond(request):
        observed.append(request.headers["accept"])
        return httpx.Response(200, json={"Answer": []})

    def client_with_mock(*args, **kwargs):
        kwargs["transport"] = httpx.MockTransport(respond)
        return original_client(*args, **kwargs)

    monkeypatch.setattr(providers.httpx, "Client", client_with_mock)
    assert providers.dns("example.org").status == "empty"
    assert providers.email_domain("user@example.org").status == "ok"
    assert observed == ["application/dns-json"] * 4


def test_geoclip_duplicate_coordinates_are_not_saved_twice():
    points = [(54.31, -2.23), (54.31, -2.23), (45.32, -122.76), (48.86, 2.29)]
    scores = [0.5, 0.4, 0.3, 0.2]
    assert unique_candidates(points, scores) == [
        {"latitude": 54.31, "longitude": -2.23, "score": 0.5},
        {"latitude": 45.32, "longitude": -122.76, "score": 0.3},
        {"latitude": 48.86, "longitude": 2.29, "score": 0.2},
    ]


def test_geoclip_worker_keeps_dependency_messages_out_of_json(monkeypatch, capsys, tmp_path):
    from osint_pinboard import geo_worker
    source = tmp_path / "sample.jpg"
    source.write_bytes(jpeg())

    class FakeGeoCLIP:
        gps_gallery = [None] * 100

        def __init__(self):
            print("No supported GPU was found.")

        def predict(self, image_path, top_k):
            assert image_path == str(source)
            assert top_k == 100
            return [(48.8582, 2.2945)], [0.5]

    module = types.ModuleType("geoclip")
    module.GeoCLIP = FakeGeoCLIP
    monkeypatch.setitem(sys.modules, "geoclip", module)
    monkeypatch.setattr(geo_worker, "version", lambda name: "test-version")
    monkeypatch.setattr(sys, "argv", ["geo_worker", str(source)])
    assert geo_worker.main() == 0
    captured = capsys.readouterr()
    assert json.loads(captured.out)["candidates"][0]["latitude"] == 48.8582
    assert json.loads(captured.out)["model_version"] == "test-version"
    assert "No supported GPU" in captured.err


def test_predict_locations_accepts_old_worker_status_line(monkeypatch):
    monkeypatch.setattr("osint_pinboard.photos.subprocess.run", lambda *args, **kwargs:
                        subprocess.CompletedProcess(args, 0,
                                                    'No supported GPU was found.\n{"candidates": [{"latitude": 48.8, "longitude": 2.2, "score": 0.1}]}\n',
                                                    ""))
    assert predict_locations(Path("sample.jpg"))[0]["latitude"] == 48.8


def test_photo_predictions_keep_batch_provenance_and_empty_run(api, monkeypatch):
    client, app = api
    case_id = client.post("/api/cases", json={"title": "Model provenance"}).json()["id"]
    photo = client.post(f"/api/cases/{case_id}/photos",
                        files={"file": ("street.jpg", jpeg(), "image/jpeg")}).json()
    values = iter([[{"latitude": 48.8, "longitude": 2.2, "score": .5,
                    "model_version": "1.3.0"}], []])
    monkeypatch.setattr("osint_pinboard.service.predict_locations", lambda path: next(values))
    first = app.state.board.predict_geoclip_photo(photo["id"])
    assert first["status"] == "ok"
    evidence = first["locations"][0]["evidence"]
    assert evidence["model_version"] == "1.3.0"
    assert evidence["photo_sha256"] == photo["sha256"]
    assert evidence["rank"] == 1
    second = app.state.board.predict_geoclip_photo(photo["id"])
    assert second["status"] == "empty" and second["locations"] == []
    comparison = app.state.board.snapshot(case_id)["location_comparisons"][0]
    assert comparison["latest_model_status"] == "empty"
    assert comparison["candidates"][0]["source_types"] == []


def test_plonk_research_candidates_keep_model_and_input_provenance(api, monkeypatch):
    client, app = api
    case_id = client.post("/api/cases", json={"title": "Research model"}).json()["id"]
    photo = client.post(f"/api/cases/{case_id}/photos",
                        files={"file": ("street.jpg", jpeg(), "image/jpeg")}).json()
    result = fake_plonk_result(50.1, 20.2, seed_for_photo_sha256(photo["sha256"]), 9, 3)
    seeds = []
    def predict(path, seed):
        seeds.append(seed)
        return result
    monkeypatch.setattr("osint_pinboard.service.predict_plonk_locations", predict)
    predicted = client.post(f"/api/photos/{photo['id']}/predict-plonk").json()
    assert predicted["status"] == "ok"
    place = predicted["locations"][0]
    assert place["method"] == "plonk" and place["score"] is None
    assert place["review_status"] == "unreviewed"
    assert place["evidence"]["photo_sha256"] == photo["sha256"]
    assert place["evidence"]["encoder_revision"] == ENCODER_REVISION
    assert place["evidence"]["cfg"] == PLONK_CFG
    assert place["evidence"]["raw_samples"] == result["samples"]
    assert seeds == [seed_for_photo_sha256(photo["sha256"])]
    comparison = app.state.board.snapshot(case_id)["location_comparisons"][0]
    assert comparison["latest_plonk_status"] == "ok"
    assert comparison["candidates"][0]["source_types"] == ["PLONK"]


def test_plonk_prediction_refreshes_existing_unreviewed_place_evidence(api, monkeypatch):
    client, app = api
    case_id = client.post("/api/cases", json={"title": "Place before model"}).json()["id"]
    photo = client.post(f"/api/cases/{case_id}/photos",
                        files={"file": ("street.jpg", jpeg(), "image/jpeg")}).json()
    clue = app.state.board.store.add_location(photo["id"], 50.0, 20.0, "ocr_wikipedia",
                                               label="Public place", evidence={"source_url": "https://example.org/place"})
    result = fake_plonk_result(50.001, 20.001, seed_for_photo_sha256(photo["sha256"]))
    monkeypatch.setattr("osint_pinboard.service.predict_plonk_locations", lambda path, seed: result)
    prediction = client.post(f"/api/photos/{photo['id']}/predict-plonk")
    assert prediction.status_code == 200
    current = next(row for row in app.state.board.snapshot(case_id)["locations"] if row["id"] == clue["id"])
    assert current["evidence"]["nearest_model_candidate"]["location_id"] == prediction.json()["locations"][0]["id"]


def test_plonk_invalid_worker_python_returns_503_and_records_error(api, monkeypatch):
    client, app = api
    case_id = client.post("/api/cases", json={"title": "Missing interpreter"}).json()["id"]
    photo = client.post(f"/api/cases/{case_id}/photos",
                        files={"file": ("street.jpg", jpeg(), "image/jpeg")}).json()
    monkeypatch.setenv("OSINT_PINBOARD_PLONK_PYTHON", "/tmp/no-such-plonk-python")
    response = client.post(f"/api/photos/{photo['id']}/predict-plonk")
    assert response.status_code == 503 and "could not start" in response.json()["detail"]
    assert app.state.board.snapshot(case_id)["runs"][-1]["status"] == "error"


def test_plonk_nonfinite_worker_result_cannot_corrupt_case_json(api, monkeypatch):
    client, app = api
    case_id = client.post("/api/cases", json={"title": "Invalid model result"}).json()["id"]
    photo = client.post(f"/api/cases/{case_id}/photos",
                        files={"file": ("street.jpg", jpeg(), "image/jpeg")}).json()
    result = fake_plonk_result(50, 20, seed_for_photo_sha256(photo["sha256"]), 1)
    result["samples"][1] = [math.nan, math.nan]
    monkeypatch.setattr("osint_pinboard.service.predict_plonk_locations", lambda path, seed: result)
    response = client.post(f"/api/photos/{photo['id']}/predict-plonk")
    assert response.status_code == 503 and "non-finite" in response.json()["detail"]
    snapshot = client.get(f"/api/cases/{case_id}")
    assert snapshot.status_code == 200 and snapshot.json()["locations"] == []


def test_capabilities_check_configured_geoclip_python(monkeypatch):
    monkeypatch.setenv("OSINT_PINBOARD_GEOCLIP_PYTHON", "/private/tmp/separate-geo-python")
    calls = []

    def fake_run(command, **kwargs):
        calls.append(command)
        return subprocess.CompletedProcess(command, 0)

    monkeypatch.setattr("osint_pinboard.photos.subprocess.run", fake_run)
    assert geoclip_available() is True
    assert calls[0][0] == "/private/tmp/separate-geo-python"
    assert calls[0][0] != sys.executable


def test_ocr_place_search_creates_sourced_candidate_and_compares_model(api, monkeypatch):
    client, app = api
    case_id = client.post("/api/cases", json={"title": "OCR landmark"}).json()["id"]
    monkeypatch.setattr("osint_pinboard.service.analyze_photo",
                        lambda path: PhotoAnalysis({}, None, "Eiffel Tower", "ok: eng"))
    photo = client.post(f"/api/cases/{case_id}/photos",
                        files={"file": ("tower.jpg", jpeg(), "image/jpeg")}).json()
    model_place = app.state.board.store.add_location(photo["id"], 48.8592, 2.2932,
                                                      "geoclip", score=0.01)

    def wiki_response(url):
        assert "gsrsearch=Eiffel+Tower" in url
        return {"query": {"pages": {
            "9232": {"title": "Eiffel Tower", "index": 1,
                     "coordinates": [{"lat": 48.85822222, "lon": 2.2945}]},
            "12232": {"title": "Gustave Eiffel", "index": 2},
        }}}

    monkeypatch.setattr("osint_pinboard.clues.fetch_json", wiki_response)
    response = client.post(f"/api/photos/{photo['id']}/clues/search")
    assert response.status_code == 200
    result = response.json()
    assert result["status"] == "ok"
    assert result["phrases"] == ["Eiffel Tower"]
    assert len(result["locations"]) == 1
    candidate = result["locations"][0]
    assert candidate["method"] == "ocr_wikipedia"
    assert candidate["review_status"] == "unreviewed"
    assert candidate["evidence"]["source_url"] == "https://en.wikipedia.org/wiki/Eiffel_Tower"
    assert candidate["evidence"]["ocr_phrase"] == "Eiffel Tower"
    assert candidate["evidence"]["nearest_model_candidate"]["location_id"] == model_place["id"]
    assert candidate["evidence"]["nearest_model_candidate"]["distance_km"] < 0.2
    assert client.post(f"/api/photos/{photo['id']}/clues/search").json()["locations"] == []
    assert len(client.get(f"/api/cases/{case_id}").json()["locations"]) == 2


def test_ocr_clue_gets_model_distance_when_prediction_runs_later(api, monkeypatch):
    client, _ = api
    case_id = client.post("/api/cases", json={"title": "Reverse order"}).json()["id"]
    monkeypatch.setattr("osint_pinboard.service.analyze_photo",
                        lambda path: PhotoAnalysis({}, None, "Eiffel Tower", "ok: eng"))
    photo = client.post(f"/api/cases/{case_id}/photos",
                        files={"file": ("tower.jpg", jpeg(), "image/jpeg")}).json()
    monkeypatch.setattr("osint_pinboard.clues.fetch_json", lambda url: {"query": {"pages": {
        "9232": {"title": "Eiffel Tower", "index": 1,
                 "coordinates": [{"lat": 48.85822222, "lon": 2.2945}]}}}})
    clue = client.post(f"/api/photos/{photo['id']}/clues/search").json()["locations"][0]
    assert "nearest_model_candidate" not in clue["evidence"]
    monkeypatch.setattr("osint_pinboard.service.predict_locations",
                        lambda path: [{"latitude": 48.8592, "longitude": 2.2932, "score": 0.01}])
    predicted = client.post(f"/api/photos/{photo['id']}/predict-geoclip").json()["locations"][0]
    updated = next(place for place in client.get(f"/api/cases/{case_id}").json()["locations"]
                   if place["id"] == clue["id"])
    assert updated["evidence"]["nearest_model_candidate"]["location_id"] == predicted["id"]


def test_model_reprediction_does_not_replace_reviewed_clue_evidence(api, monkeypatch):
    client, app = api
    case_id = client.post("/api/cases", json={"title": "Reviewed clue"}).json()["id"]
    monkeypatch.setattr("osint_pinboard.service.analyze_photo",
                        lambda path: PhotoAnalysis({}, None, "Eiffel Tower", "ok: eng"))
    photo = client.post(f"/api/cases/{case_id}/photos",
                        files={"file": ("tower.jpg", jpeg(), "image/jpeg")}).json()
    monkeypatch.setattr("osint_pinboard.clues.fetch_json", lambda url: {"query": {"pages": {
        "9232": {"title": "Eiffel Tower", "index": 1,
                 "coordinates": [{"lat": 48.85822222, "lon": 2.2945}]}}}})
    clue = client.post(f"/api/photos/{photo['id']}/clues/search").json()["locations"][0]
    model_points = [{"latitude": 48.9, "longitude": 2.3, "score": 0.01}]
    monkeypatch.setattr("osint_pinboard.service.predict_locations", lambda path: model_points)
    first = client.post(f"/api/photos/{photo['id']}/predict-geoclip").json()["locations"][0]
    model_points[:] = [{"latitude": 48.8585, "longitude": 2.2945, "score": 0.02}]
    second = client.post(f"/api/photos/{photo['id']}/predict-geoclip").json()["locations"][0]
    unreviewed = app.state.board.store.get_location(clue["id"])
    assert unreviewed["evidence"]["nearest_model_candidate"]["location_id"] == second["id"]
    assert unreviewed["evidence"]["nearest_model_candidate"]["location_id"] != first["id"]
    reviewed = client.patch(f"/api/locations/{clue['id']}/review",
                            json={"status": "confirmed"}).json()
    original_evidence = reviewed["evidence"]
    model_points[:] = [{"latitude": 48.85822222, "longitude": 2.2945, "score": 0.03}]
    assert client.post(f"/api/photos/{photo['id']}/predict-geoclip").status_code == 200
    current = app.state.board.store.get_location(clue["id"])
    assert current["review_status"] == "confirmed"
    assert current["evidence"] == original_evidence
    assert app.state.board.store.update_location_evidence(clue["id"], {"wrong": "replacement"})["evidence"] == original_evidence


def test_model_failure_is_recorded_in_case_history(api, monkeypatch):
    client, _ = api
    case_id = client.post("/api/cases", json={"title": "Model failure"}).json()["id"]
    photo = client.post(f"/api/cases/{case_id}/photos",
                        files={"file": ("street.jpg", jpeg(), "image/jpeg")}).json()

    def unavailable(_):
        raise RuntimeError("Model unavailable")

    monkeypatch.setattr("osint_pinboard.service.predict_locations", unavailable)
    assert client.post(f"/api/photos/{photo['id']}/predict-geoclip").status_code == 503
    runs = client.get(f"/api/cases/{case_id}").json()["runs"]
    geoclip_runs = [run for run in runs if run["provider"] == "geoclip"]
    assert len(geoclip_runs) == 1
    assert geoclip_runs[0]["status"] == "error"
    assert "Model unavailable" in geoclip_runs[0]["message"]


def test_visual_model_output_yields_bounded_reviewable_clues():
    raw = {
        "caption": "A cafe beside a road.",
        "grounding": [
            {"label": "a sign", "bbox": [70, 10, 95, 45]},
            {"label": "The sign", "bbox": [70, 11, 95, 45]},
            {"label": "a shop sign", "bbox": [10, 10, 65, 40]},
        ],
        "regions": [
            {"label": "a building", "bbox": [0, 0, 100, 100]},
            {"label": "stone building facade with arched windows", "bbox": [0, 0, 70, 90]},
        ],
        "ocr": [
            {"label": "SEOUL CAFE", "bbox": [15, 15, 60, 15, 60, 30, 15, 30]},
            {"label": "SPEED", "bbox": [74, 11, 91, 11, 91, 20, 74, 20]},
            {"label": "30", "bbox": [75, 15, 90, 15, 90, 35, 75, 35]},
            {"label": "unrelated text", "bbox": [0, 60, 50, 60, 50, 75, 0, 75]},
            {"label": "invalid", "bbox": [float("nan"), 0, 10, 10]},
        ],
    }
    clues = build_clues(raw, 100, 100, revision="test-revision")
    assert {clue["kind"] for clue in clues} == {"scene", "road_sign", "storefront_sign", "building",
                                                "sign_text", "text"}
    cafe = next(clue for clue in clues if clue["label"] == "SEOUL CAFE")
    assert cafe["kind"] == "sign_text"
    assert cafe["bbox"] == [15, 15, 60, 30]
    assert cafe["evidence"]["model"] == MODEL_ID
    assert cafe["evidence"]["revision"] == "test-revision"
    assert cafe["evidence"]["classification_basis"] == "text_inside_sign_region"
    road = next(clue for clue in clues if clue["kind"] == "road_sign")
    assert road["evidence"]["supporting_text"] == "SPEED 30"
    assert len([clue for clue in clues if clue["kind"] == "road_sign"]) == 1
    assert len([clue for clue in clues if clue["kind"] == "building"]) == 1


def test_visual_worker_protocol_ignores_dependency_stdout(monkeypatch):
    monkeypatch.setattr("osint_pinboard.visual.subprocess.run", lambda *args, **kwargs:
                        subprocess.CompletedProcess(args, 0,
                                                    'No supported GPU was found.\n{"model": "fixture", "clues": []}\n',
                                                    ""))
    assert inspect_visual(Path("sample.jpg"))["clues"] == []


def test_visual_output_discards_model_artifacts():
    raw = {"regions": [{"label": "Eiffel Tower", "bbox": [0, 0, 1000, 1300]},
                       {"label": "Eiffel Tower", "bbox": [350, 400, 600, 900]}],
           "grounding": [{"label": "The tower", "bbox": [360, 410, 590, 890]}],
           "ocr": [{"label": "unreadable", "bbox": [958, 1206, 959, 1206, 959, 1275, 958, 1275]}]}
    clues = build_clues(raw, 1000, 1300)
    assert [(clue["kind"], clue["label"]) for clue in clues] == [("building", "Eiffel Tower")]
    closeup = build_clues({"regions": [{"label": "building facade", "bbox": [0, 0, 100, 100]}]},
                          100, 100)
    assert closeup[0]["kind"] == "building"


def test_design_description_is_not_a_sign():
    clues = build_clues({"regions": [{"label": "a design on a wall", "bbox": [0, 0, 45, 45]},
                                      {"label": "a sign", "bbox": [50, 0, 95, 45]}],
                         "ocr": [{"label": "ABC", "bbox": [5, 5, 30, 5, 30, 25, 5, 25]}]}, 100, 100)
    assert [(clue["kind"], clue["label"]) for clue in clues] == [("sign", "a sign"), ("text", "ABC")]


def test_visual_inspection_persists_clues_and_review_without_duplicates(api, monkeypatch, tmp_path, capsys):
    client, _ = api
    case_id = client.post("/api/cases", json={"title": "Visual inspection"}).json()["id"]
    photo = client.post(f"/api/cases/{case_id}/photos",
                        files={"file": ("street.jpg", jpeg(), "image/jpeg")}).json()
    clues = build_clues({"caption": "A brick building with a cafe sign.",
                         "grounding": [{"label": "shop sign", "bbox": [10, 10, 70, 50]}]},
                        128, 96, revision="fixture")
    monkeypatch.setattr("osint_pinboard.service.inspect_visual",
                        lambda path: {"model": MODEL_ID, "clues": clues})
    result = client.post(f"/api/photos/{photo['id']}/inspect")
    assert result.status_code == 200
    saved = result.json()["visual_clues"]
    assert len(saved) == 2
    assert all(clue["review_status"] == "unreviewed" for clue in saved)
    assert client.get(f"/api/photos/{photo['id']}/visual-clues").json() == saved
    clue_id = saved[1]["id"]
    assert client.patch(f"/api/visual-clues/{clue_id}/review",
                        json={"status": "confirmed"}).json()["review_status"] == "confirmed"
    repeated = client.post(f"/api/photos/{photo['id']}/inspect").json()["visual_clues"]
    assert len(repeated) == 2
    assert repeated[1]["id"] == clue_id
    assert repeated[1]["review_status"] == "confirmed"
    snapshot = client.get(f"/api/cases/{case_id}").json()
    assert snapshot["schema_version"] == 6
    assert len(snapshot["visual_clues"]) == 2
    assert len([run for run in snapshot["runs"] if run["provider"] == "florence2"]) == 2
    assert main(["--data-dir", str(tmp_path), "visual", "review", clue_id, "rejected"]) == 0
    assert json.loads(capsys.readouterr().out)["review_status"] == "rejected"
    assert client.get(f"/api/photos/{photo['id']}/visual-clues").json()[1]["review_status"] == "rejected"
    bundle = client.get(f"/api/cases/{case_id}/bundle")
    with zipfile.ZipFile(io.BytesIO(bundle.content)) as archive:
        exported = json.loads(archive.read("manifest.json"))
    assert exported["visual_clues"][1]["review_status"] == "rejected"
    assert client.delete(f"/api/photos/{photo['id']}").status_code == 200
    assert client.get(f"/api/photos/{photo['id']}/visual-clues").status_code == 404
    assert client.get(f"/api/cases/{case_id}").json()["visual_clues"] == []


def test_visual_text_can_feed_explicit_place_search(api, monkeypatch):
    client, _ = api
    case_id = client.post("/api/cases", json={"title": "Visual text"}).json()["id"]
    monkeypatch.setattr("osint_pinboard.service.analyze_photo",
                        lambda path: PhotoAnalysis({}, None, "", "unavailable"))
    photo = client.post(f"/api/cases/{case_id}/photos",
                        files={"file": ("tower.jpg", jpeg(), "image/jpeg")}).json()
    clues = build_clues({"ocr": [{"label": "Eiffel Tower",
                                  "bbox": [5, 5, 100, 5, 100, 30, 5, 30]}]}, 128, 96)
    monkeypatch.setattr("osint_pinboard.service.inspect_visual",
                        lambda path: {"model": MODEL_ID, "clues": clues})
    seen = []

    def wiki_response(url):
        seen.append(url)
        return {"query": {"pages": {"9232": {"title": "Eiffel Tower", "index": 1,
                                             "coordinates": [{"lat": 48.85822222, "lon": 2.2945}]}}}}

    monkeypatch.setattr("osint_pinboard.clues.fetch_json", wiki_response)
    inspected = client.post(f"/api/photos/{photo['id']}/inspect")
    assert inspected.status_code == 200
    assert seen == []
    clue_id = inspected.json()["visual_clues"][0]["id"]
    client.patch(f"/api/visual-clues/{clue_id}/review", json={"status": "rejected"})
    assert client.post(f"/api/photos/{photo['id']}/clues/search").json()["phrases"] == []
    assert seen == []
    client.patch(f"/api/visual-clues/{clue_id}/review", json={"status": "unreviewed"})
    found = client.post(f"/api/photos/{photo['id']}/clues/search").json()
    assert found["phrases"] == ["Eiffel Tower"]
    assert found["locations"][0]["method"] == "ocr_wikipedia"
    assert len(seen) == 1


def test_named_building_yields_sourced_place_candidate_only_on_request(api, monkeypatch):
    assert named_visual_phrase("building", "Eiffel Tower") == "Eiffel Tower"
    assert named_visual_phrase("building", "The tower") is None
    client, app = api
    case_id = client.post("/api/cases", json={"title": "Named building"}).json()["id"]
    monkeypatch.setattr("osint_pinboard.service.analyze_photo",
                        lambda path: PhotoAnalysis({}, None, "", "unavailable"))
    photo = client.post(f"/api/cases/{case_id}/photos",
                        files={"file": ("tower.jpg", jpeg(), "image/jpeg")}).json()
    clues = build_clues({"regions": [{"label": "Eiffel Tower", "bbox": [20, 5, 100, 90]},
                                     {"label": "The tower", "bbox": [22, 6, 98, 88]}]}, 128, 96)
    monkeypatch.setattr("osint_pinboard.service.inspect_visual",
                        lambda path: {"model": MODEL_ID, "clues": clues})
    calls = []

    def wiki_response(url):
        calls.append(url)
        return {"query": {"pages": {"9232": {"title": "Eiffel Tower", "index": 1,
                                             "coordinates": [{"lat": 48.85822222, "lon": 2.2945}]}}}}

    monkeypatch.setattr("osint_pinboard.clues.fetch_json", wiki_response)
    visual = client.post(f"/api/photos/{photo['id']}/inspect").json()["visual_clues"][0]
    assert calls == []
    found = client.post(f"/api/photos/{photo['id']}/clues/search").json()
    assert found["phrases"] == ["Eiffel Tower"]
    location = found["locations"][0]
    assert location["method"] == "visual_wikipedia"
    assert location["evidence"]["visual_clue_id"] == visual["id"]
    assert location["evidence"]["phrase_source"] == "visual_name"
    assert location["source_visual_clue_review_status"] == "unreviewed"
    assert "ocr_phrase" not in location["evidence"]
    assert len(calls) == 1
    monkeypatch.setattr("osint_pinboard.service.predict_locations",
                        lambda path: [{"latitude": 48.8592, "longitude": 2.2932, "score": 0.01}])
    predicted = client.post(f"/api/photos/{photo['id']}/predict-geoclip").json()["locations"][0]
    updated = app.state.board.store.get_location(location["id"])
    assert updated["evidence"]["nearest_model_candidate"]["location_id"] == predicted["id"]
    reviewed = client.patch(f"/api/locations/{location['id']}/review",
                            json={"status": "confirmed"}).json()
    preserved_evidence = reviewed["evidence"]
    client.patch(f"/api/visual-clues/{visual['id']}/review", json={"status": "rejected"})
    current = next(place for place in client.get(f"/api/cases/{case_id}").json()["locations"]
                   if place["id"] == location["id"])
    assert current["review_status"] == "confirmed"
    assert current["source_visual_clue_review_status"] == "rejected"
    assert current["evidence"] == preserved_evidence
    assert app.state.board.store.get_location(location["id"])["source_visual_clue_review_status"] == "rejected"
    bundle = client.get(f"/api/cases/{case_id}/bundle")
    with zipfile.ZipFile(io.BytesIO(bundle.content)) as archive:
        exported = json.loads(archive.read("manifest.json"))
    assert next(place for place in exported["locations"] if place["id"] == location["id"])[
        "source_visual_clue_review_status"] == "rejected"
    assert any(run["provider"] == "wikipedia_places" for run in client.get(f"/api/cases/{case_id}").json()["runs"])


def test_place_search_budget_does_not_hide_direct_ocr(api, monkeypatch):
    client, app = api
    case_id = client.post("/api/cases", json={"title": "Mixed clues"}).json()["id"]
    monkeypatch.setattr("osint_pinboard.service.analyze_photo",
                        lambda path: PhotoAnalysis({}, None, "Direct OCR Place", "ok: eng"))
    photo = client.post(f"/api/cases/{case_id}/photos",
                        files={"file": ("street.jpg", jpeg(), "image/jpeg")}).json()
    for label in ("Big Ben", "London Bridge", "Empire State Building",
                  "Golden Gate Bridge", "Statue of Liberty"):
        app.state.board.store.add_visual_clue(photo["id"], "landmark", label, [0, 0, 50, 50],
                                              {"model": MODEL_ID, "task": "fixture"})
    app.state.board.store.add_visual_clue(photo["id"], "sign_text", "LOCAL SHOP", [55, 0, 95, 30],
                                          {"model": MODEL_ID, "task": "fixture"})
    calls = []

    def wiki_response(phrase):
        calls.append(phrase)
        return []

    monkeypatch.setattr("osint_pinboard.service.search_wikipedia_places", wiki_response)
    result = client.post(f"/api/photos/{photo['id']}/clues/search").json()
    assert result["phrases"] == calls
    assert len(calls) == 5
    assert calls[:3] == ["Direct OCR Place", "Big Ben", "LOCAL SHOP"]


def test_place_search_sends_only_reviewed_phrases(api, monkeypatch):
    client, app = api
    case_id = client.post("/api/cases", json={"title": "Reviewed query"}).json()["id"]
    monkeypatch.setattr("osint_pinboard.service.analyze_photo",
                        lambda path: PhotoAnalysis({}, None, "ait\niin", "ok: eng"))
    photo = client.post(f"/api/cases/{case_id}/photos",
                        files={"file": ("tower.jpg", jpeg(), "image/jpeg")}).json()
    app.state.board.store.add_visual_clue(photo["id"], "building", "The Eiffel tower",
                                          [0, 0, 50, 50], {"source": "model"})
    phrases = client.get(f"/api/photos/{photo['id']}/clues/phrases").json()
    assert [item["phrase"] for item in phrases] == ["ait", "iin", "The Eiffel tower"]
    assert phrases[-1]["source"] == "visual_name"
    calls = []

    def wiki_response(phrase):
        calls.append(phrase)
        return []

    monkeypatch.setattr("osint_pinboard.service.search_wikipedia_places", wiki_response)
    monkeypatch.setattr("osint_pinboard.service.search_osm_places",
                        lambda phrase: pytest.fail("Omitted sources must not query Photon"))
    monkeypatch.setattr("osint_pinboard.service.search_bluesky_place_mentions",
                        lambda phrase: pytest.fail("Omitted sources must not query Bluesky"))
    result = client.post(f"/api/photos/{photo['id']}/clues/search",
                         json={"phrases": ["The Eiffel tower"]})
    assert result.status_code == 200
    assert result.json()["phrases"] == calls == ["The Eiffel tower"]
    assert result.json()["sources"] == ["wikipedia"]
    assert client.post(f"/api/photos/{photo['id']}/clues/search",
                       json={"phrases": ["invented place"]}).status_code == 422
    assert client.post(f"/api/photos/{photo['id']}/clues/search",
                       json={"phrases": ["ait", "ait"]}).status_code == 422
    assert calls == ["The Eiffel tower"]


def test_visual_worker_failure_is_recorded(api, monkeypatch):
    client, _ = api
    case_id = client.post("/api/cases", json={"title": "Vision unavailable"}).json()["id"]
    photo = client.post(f"/api/cases/{case_id}/photos",
                        files={"file": ("street.jpg", jpeg(), "image/jpeg")}).json()

    def unavailable(_):
        raise RuntimeError("Model unavailable")

    monkeypatch.setattr("osint_pinboard.service.inspect_visual", unavailable)
    assert client.post(f"/api/photos/{photo['id']}/inspect").status_code == 503
    snapshot = client.get(f"/api/cases/{case_id}").json()
    assert snapshot["visual_clues"] == []
    vision_runs = [run for run in snapshot["runs"] if run["provider"] == "florence2"]
    assert len(vision_runs) == 1
    assert vision_runs[0]["status"] == "error"


def test_reanalysis_adds_later_ocr_without_losing_review(api, monkeypatch):
    client, _ = api
    case_id = client.post("/api/cases", json={"title": "Later OCR"}).json()["id"]
    monkeypatch.setattr("osint_pinboard.service.analyze_photo",
                        lambda path: PhotoAnalysis({}, None, "", "unavailable"))
    data = jpeg()
    photo = client.post(f"/api/cases/{case_id}/photos",
                        files={"file": ("street.jpg", data, "image/jpeg")}).json()
    location = client.post(f"/api/photos/{photo['id']}/locations",
                           json={"latitude": 48.8582, "longitude": 2.2945}).json()
    client.patch(f"/api/locations/{location['id']}/review", json={"status": "confirmed"})

    monkeypatch.setattr("osint_pinboard.service.analyze_photo",
                        lambda path: PhotoAnalysis({}, None, "Eiffel Tower", "ok: eng"))
    assert client.post(f"/api/cases/{case_id}/photos",
                       files={"file": ("street.jpg", data, "image/jpeg")}).json()["ocr_text"] == ""
    updated = client.post(f"/api/photos/{photo['id']}/analyze").json()
    assert updated["id"] == photo["id"]
    assert updated["ocr_text"] == "Eiffel Tower"
    snapshot = client.get(f"/api/cases/{case_id}").json()
    assert next(place for place in snapshot["locations"] if place["id"] == location["id"])["review_status"] == "confirmed"
    assert any(obs["source"] == "tesseract" and obs["data"]["text"] == "Eiffel Tower"
               for obs in snapshot["observations"])


def test_photo_candidates_and_bundle(api, monkeypatch):
    client, app = api
    case_id = client.post("/api/cases", json={"title": "Photo"}).json()["id"]
    assert client.post(f"/api/cases/{case_id}/photos",
                       files={"file": ("bad.jpg", b"\xff\xd8\xffbad", "image/jpeg")}).status_code == 422
    assert app.state.board.store.snapshot(case_id)["photos"] == []

    data = jpeg()
    photo = client.post(f"/api/cases/{case_id}/photos",
                        files={"file": ("street.jpg", data, "image/jpeg")}).json()
    assert photo["sha256"]
    assert client.get(f"/api/photos/{photo['id']}/file").content == data
    assert client.post(f"/api/cases/{case_id}/photos",
                       files={"file": ("copy.jpg", data, "image/jpeg")}).json()["id"] == photo["id"]

    candidate = client.post(f"/api/photos/{photo['id']}/locations",
                            json={"latitude": 37.5665, "longitude": 126.978,
                                  "label": "Seoul City Hall",
                                  "evidence": {"clue": "manual map comparison"}}).json()
    assert candidate["method"] == "manual"
    assert client.patch(f"/api/locations/{candidate['id']}/review",
                        json={"status": "confirmed"}).json()["review_status"] == "confirmed"
    assert client.post(f"/api/photos/{photo['id']}/locations",
                       json={"latitude": 91, "longitude": 1}).status_code == 422
    with pytest.raises(ValueError, match="Coordinates out of range"):
        app.state.board.store.add_location(photo["id"], math.nan, 1, "manual")

    monkeypatch.setattr("osint_pinboard.service.predict_locations",
                        lambda path: [{"latitude": 35.0, "longitude": 129.0, "score": 0.35}])
    predicted = client.post(f"/api/photos/{photo['id']}/predict-geoclip").json()
    assert predicted["locations"][0]["method"] == "geoclip"
    assert predicted["locations"][0]["review_status"] == "unreviewed"
    assert any(run["provider"] == "geoclip" for run in client.get(f"/api/cases/{case_id}").json()["runs"])

    bundle = client.get(f"/api/cases/{case_id}/bundle")
    assert bundle.status_code == 200
    with zipfile.ZipFile(io.BytesIO(bundle.content)) as archive:
        manifest = json.loads(archive.read("manifest.json"))
        assert len(manifest["locations"]) == 2
        assert archive.read(f"photos/{photo['stored_name']}") == data
    assert client.delete(f"/api/cases/{case_id}").status_code == 200
    assert not app.state.board.store.uploads.joinpath(photo["stored_name"]).exists()


@pytest.mark.skipif(shutil.which("exiftool") is None, reason="ExifTool not installed")
def test_exif_gps_becomes_unreviewed_candidate(api, tmp_path):
    client, _ = api
    image_path = tmp_path / "gps.jpg"
    image_path.write_bytes(jpeg())
    subprocess.run(["exiftool", "-overwrite_original", "-GPSLatitude=37.5665",
                    "-GPSLatitudeRef=N", "-GPSLongitude=126.9780", "-GPSLongitudeRef=E",
                    str(image_path)], check=True, capture_output=True)
    case_id = client.post("/api/cases", json={"title": "GPS"}).json()["id"]
    photo = client.post(f"/api/cases/{case_id}/photos",
                        files={"file": ("gps.jpg", image_path.read_bytes(), "image/jpeg")}).json()
    location = client.get(f"/api/cases/{case_id}").json()["locations"][0]
    assert location["photo_id"] == photo["id"]
    assert location["method"] == "exif"
    assert location["review_status"] == "unreviewed"
    assert abs(location["latitude"] - 37.5665) < 0.0001
    assert abs(location["longitude"] - 126.978) < 0.0001


def test_cli_case_flow(tmp_path, capsys):
    data_dir = str(tmp_path / "cli-data")
    assert main(["--data-dir", data_dir, "case", "create", "CLI case"]) == 0
    case = json.loads(capsys.readouterr().out)
    assert main(["--data-dir", data_dir, "case", "show", case["id"]]) == 0
    assert json.loads(capsys.readouterr().out)["case"]["title"] == "CLI case"


def test_cli_distinct_person_and_profile_match(tmp_path, capsys):
    data_dir = str(tmp_path / "cli-people")
    store = Store(Path(data_dir))
    case = store.create_case("CLI namesakes")
    profile = store.upsert_entity(case["id"], "profile", "https://example.org/alex",
                                  "https://example.org/alex")
    store.close()
    assert main(["--data-dir", data_dir, "person", "create", case["id"],
                 "Alex Morgan", "Researcher"]) == 0
    person = json.loads(capsys.readouterr().out)
    assert main(["--data-dir", data_dir, "profile-match", "add", person["id"],
                 profile["id"], "--evidence", "Official biography"]) == 0
    match = json.loads(capsys.readouterr().out)
    assert main(["--data-dir", data_dir, "profile-match", "review", match["id"],
                 "confirmed"]) == 0
    assert json.loads(capsys.readouterr().out)["review_status"] == "confirmed"
    assert main(["--data-dir", data_dir, "case", "show", case["id"]]) == 0
    snapshot = json.loads(capsys.readouterr().out)
    assert snapshot["profile_matches"][0]["evidence"] == "Official biography"


def test_sourced_relationship_claims_distinguish_people_and_places(api, tmp_path):
    client, app = api
    case_id = client.post("/api/cases", json={"title": "Relationship evidence"}).json()["id"]
    other_case = client.post("/api/cases", json={"title": "Unrelated"}).json()["id"]
    first = client.post(f"/api/cases/{case_id}/people", json={
        "display_name": "Alex Morgan", "distinguishing_details": "Illustrator"}).json()
    second = client.post(f"/api/cases/{case_id}/people", json={
        "display_name": "Alex Morgan", "distinguishing_details": "Restaurant employee"}).json()
    outsider = client.post(f"/api/cases/{other_case}/people", json={
        "display_name": "Alex Morgan", "distinguishing_details": "Different case"}).json()
    place = client.post(f"/api/cases/{case_id}/entities", json={
        "type": "place", "value": "Harbor Cafe, East Branch, FL"}).json()
    other_branch = client.post(f"/api/cases/{case_id}/entities", json={
        "type": "place", "value": "Harbor Cafe, West Branch, FL"}).json()
    friend = client.post(f"/api/people/{first['id']}/relationship-claims", json={
        "relation": "friend_of", "target_person_id": second["id"],
        "source_excerpt": "Alex calls this person a friend", "source_url": "https://example.org/post",
        "source_date": "2025-07-01"}).json()
    works = client.post(f"/api/people/{second['id']}/relationship-claims", json={
        "relation": "works_at", "target_entity_id": place["id"],
        "source_excerpt": "Staff introduction for the east branch", "source_url": "https://example.org/staff"}).json()
    assert friend["review_status"] == works["review_status"] == "unreviewed"
    assert friend["target_person_id"] == second["id"]
    assert works["target_entity_id"] == place["id"] != other_branch["id"]
    assert client.post(f"/api/people/{first['id']}/relationship-claims", json={
        "relation": "friend_of", "target_person_id": outsider["id"],
        "source_excerpt": "Wrong case", "source_url": "https://example.org/other"}).status_code == 404
    assert client.post(f"/api/people/{first['id']}/relationship-claims", json={
        "relation": "works_at", "target_person_id": second["id"],
        "source_excerpt": "Wrong target kind", "source_url": "https://example.org/other"}).status_code == 422
    assert client.post(f"/api/people/{second['id']}/relationship-claims", json={
        "relation": "works_at", "target_entity_id": place["id"],
        "source_excerpt": "No URL", "source_url": ""}).status_code == 422
    assert client.post(f"/api/people/{second['id']}/relationship-claims", json={
        "relation": "works_at", "target_entity_id": place["id"],
        "source_excerpt": "Duplicate", "source_url": "https://example.org/staff"}).status_code == 422
    assert client.patch(f"/api/relationship-claims/{works['id']}", json={
        "review_status": "confirmed"}).json()["review_status"] == "confirmed"
    revised = client.patch(f"/api/relationship-claims/{works['id']}", json={
        "source_excerpt": "Revised source excerpt"}).json()
    assert revised["review_status"] == "unreviewed"
    assert client.patch(f"/api/relationship-claims/{works['id']}", json={
        "source_excerpt": "Another revision", "review_status": "confirmed"}).status_code == 422
    snapshot = client.get(f"/api/cases/{case_id}").json()
    assert snapshot["schema_version"] == 6
    assert len(snapshot["relationship_claims"]) == 2
    bundle = tmp_path / "relationships.zip"
    app.state.board.export_bundle(case_id, bundle)
    with zipfile.ZipFile(bundle) as archive:
        assert len(json.loads(archive.read("manifest.json"))["relationship_claims"]) == 2
    assert client.delete(f"/api/people/{second['id']}").status_code == 200
    assert client.get(f"/api/cases/{case_id}").json()["relationship_claims"] == []


def test_relationship_source_uniqueness_and_identity_edits_reset_review(api):
    client, _ = api
    case_id = client.post("/api/cases", json={"title": "Identity correction"}).json()["id"]
    source = client.post(f"/api/cases/{case_id}/people", json={
        "display_name": "Alex Morgan", "distinguishing_details": "Illustrator"}).json()
    target = client.post(f"/api/cases/{case_id}/people", json={
        "display_name": "Taylor Lane", "distinguishing_details": "Restaurant worker"}).json()
    profile = client.post(f"/api/cases/{case_id}/entities", json={
        "type": "profile", "value": "https://example.org/alex"}).json()
    match = client.post(f"/api/people/{source['id']}/profile-matches", json={
        "profile_id": profile["id"], "evidence": "Public biography"}).json()
    first = client.post(f"/api/people/{source['id']}/relationship-claims", json={
        "relation": "friend_of", "target_person_id": target["id"],
        "source_excerpt": "Calls Taylor a friend", "source_url": "https://example.org/a"}).json()
    second = client.post(f"/api/people/{source['id']}/relationship-claims", json={
        "relation": "friend_of", "target_person_id": target["id"],
        "source_excerpt": "Another post", "source_url": "https://example.org/b"}).json()
    assert client.patch(f"/api/relationship-claims/{second['id']}", json={
        "source_url": "https://example.org/a"}).status_code == 422
    assert client.patch(f"/api/relationship-claims/{second['id']}", json={
        "review_status": "rejected"}).status_code == 200
    assert client.patch(f"/api/relationship-claims/{first['id']}", json={
        "review_status": "confirmed"}).status_code == 200
    assert client.patch(f"/api/profile-matches/{match['id']}", json={
        "review_status": "confirmed"}).status_code == 200
    client.patch(f"/api/people/{source['id']}", json={"notes": "Formatting correction"})
    snapshot = client.get(f"/api/cases/{case_id}").json()
    assert {claim["review_status"] for claim in snapshot["relationship_claims"]} == {"confirmed", "rejected"}
    assert snapshot["profile_matches"][0]["review_status"] == "confirmed"
    assert client.patch(f"/api/people/{target['id']}", json={
        "distinguishing_details": "Different Taylor Lane"}).status_code == 200
    snapshot = client.get(f"/api/cases/{case_id}").json()
    assert {claim["review_status"] for claim in snapshot["relationship_claims"]} == {"unreviewed"}
    assert snapshot["profile_matches"][0]["review_status"] == "confirmed"
    assert client.patch(f"/api/relationship-claims/{first['id']}", json={
        "review_status": "confirmed"}).status_code == 200
    assert client.patch(f"/api/people/{source['id']}", json={
        "display_name": "Another Alex Morgan"}).status_code == 200
    snapshot = client.get(f"/api/cases/{case_id}").json()
    assert {claim["review_status"] for claim in snapshot["relationship_claims"]} == {"unreviewed"}
    assert snapshot["profile_matches"][0]["review_status"] == "unreviewed"


def test_solar_check_compares_candidates_without_rewriting_location_review(api, tmp_path):
    client, app = api
    case_id = client.post("/api/cases", json={"title": "Shadow comparison"}).json()["id"]
    photo = client.post(f"/api/cases/{case_id}/photos",
                        files={"file": ("shadow.jpg", jpeg(), "image/jpeg")}).json()
    near = client.post(f"/api/photos/{photo['id']}/locations", json={
        "latitude": 51.5, "longitude": 0, "label": "London candidate"}).json()
    far = client.post(f"/api/photos/{photo['id']}/locations", json={
        "latitude": 0, "longitude": 180, "label": "Other candidate"}).json()
    client.patch(f"/api/locations/{near['id']}/review", json={"status": "confirmed"})
    body = {"captured_at": "2026-06-21T13:00:00+01:00",
            "capture_time_source": "Camera clock checked against published livestream",
            "object_height": 1, "shadow_length": 0.5, "time_uncertainty_minutes": 5,
            "tolerance_deg": 10}
    assert client.post(f"/api/photos/{photo['id']}/solar-checks", json={
        **body, "captured_at": "2026-06-21T13:00:00"}).status_code == 422
    assert client.post(f"/api/photos/{photo['id']}/solar-checks", json={
        **body, "shadow_azimuth_deg": 180}).status_code == 422
    check = client.post(f"/api/photos/{photo['id']}/solar-checks", json=body).json()
    assert check["captured_at"] == "2026-06-21T12:00:00+00:00"
    assert {row["location_id"] for row in check["results"]} == {near["id"], far["id"]}
    assert next(row for row in check["results"] if row["location_id"] == near["id"])["status"] == "elevation_only"
    assert next(row for row in check["results"] if row["location_id"] == far["id"])["status"] == "sun_below_horizon"
    snapshot = client.get(f"/api/cases/{case_id}").json()
    assert len(snapshot["solar_checks"]) == 1
    assert next(loc for loc in snapshot["locations"] if loc["id"] == near["id"])["review_status"] == "confirmed"
    bundle = tmp_path / "shadow.zip"
    app.state.board.export_bundle(case_id, bundle)
    with zipfile.ZipFile(bundle) as archive:
        assert len(json.loads(archive.read("manifest.json"))["solar_checks"]) == 1
    assert client.delete(f"/api/solar-checks/{check['id']}").status_code == 200
    assert client.get(f"/api/cases/{case_id}").json()["solar_checks"] == []
