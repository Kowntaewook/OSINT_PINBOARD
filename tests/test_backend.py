from __future__ import annotations

import io
import json
import math
import shutil
import subprocess
import zipfile

import pytest
from fastapi.testclient import TestClient
from PIL import Image

from osint_pinboard.api import create_app
from osint_pinboard.cli import main
from osint_pinboard.providers import PROVIDERS
from osint_pinboard.types import Finding, LookupResult


def jpeg() -> bytes:
    image = Image.new("RGB", (128, 96), (210, 220, 230))
    buffer = io.BytesIO()
    image.save(buffer, format="JPEG")
    return buffer.getvalue()


@pytest.fixture
def api(tmp_path):
    app = create_app(tmp_path)
    with TestClient(app) as client:
        token = app.state.board.api_token
        client.headers["Authorization"] = f"Bearer {token}"
        yield client, app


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
    predicted = client.post(f"/api/photos/{photo['id']}/predict").json()
    assert predicted["locations"][0]["method"] == "geoclip"
    assert predicted["locations"][0]["review_status"] == "unreviewed"
    assert client.get(f"/api/cases/{case_id}").json()["runs"][0]["provider"] == "geoclip"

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
