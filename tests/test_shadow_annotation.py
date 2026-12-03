import io
import sqlite3

from fastapi.testclient import TestClient
from PIL import Image

from osint_pinboard.api import create_app
from osint_pinboard.db import Store


def _rotated_jpeg():
    image = Image.new("RGB", (120, 80), "white")
    exif = Image.Exif()
    exif[274] = 6
    output = io.BytesIO()
    image.save(output, format="JPEG", exif=exif)
    return output.getvalue()


def test_oriented_photo_marks_are_saved_without_replacing_physical_measurements(tmp_path):
    app = create_app(tmp_path)
    with TestClient(app) as client:
        client.headers["Authorization"] = f"Bearer {app.state.board.api_token}"
        case_id = client.post("/api/cases", json={"title": "Shadow marks"}).json()["id"]
        photo = client.post(f"/api/cases/{case_id}/photos", files={
            "file": ("rotated.jpg", _rotated_jpeg(), "image/jpeg")}).json()
        photo_id = photo["id"]
        assert client.get(f"/api/photos/{photo_id}/oriented-image", headers={"Authorization": ""}).status_code == 401
        preview = client.get(f"/api/photos/{photo_id}/oriented-image")
        assert preview.status_code == 200 and preview.headers["content-type"] == "image/jpeg"
        with Image.open(io.BytesIO(preview.content)) as shown:
            assert shown.size == (80, 120)
        client.post(f"/api/photos/{photo_id}/locations", json={
            "latitude": 51.5, "longitude": 0, "label": "London"})
        body = {"captured_at": "2026-06-21T13:00:00+01:00", "capture_time_source": "Camera clock verified",
                "object_height": 2, "shadow_length": 1, "annotation": {"points": {
                    "top": {"x": 0.2, "y": 0.2}, "base": {"x": 0.2, "y": 0.7},
                    "tip": {"x": 0.7, "y": 0.7}}}}
        response = client.post(f"/api/photos/{photo_id}/solar-checks", json=body)
        assert response.status_code == 201, response.text
        check = response.json()
        assert check["annotation"]["coordinate_system"] == "exif_transposed_normalized"
        assert check["annotation"]["image_width"] == 80
        assert check["annotation"]["object_height_px"] == 60
        assert check["annotation"]["shadow_length_px"] == 40
        assert (check["object_height"], check["shadow_length"]) == (2, 1)
        assert client.get(f"/api/cases/{case_id}").json()["solar_checks"][0]["annotation"] == check["annotation"]
        invalid = {**body, "annotation": {"points": {**body["annotation"]["points"],
                    "tip": {"x": 1.1, "y": 0.7}}}}
        assert client.post(f"/api/photos/{photo_id}/solar-checks", json=invalid).status_code == 422
        legacy = client.post(f"/api/photos/{photo_id}/solar-checks", json={**body, "annotation": None})
        assert legacy.status_code == 201 and legacy.json()["annotation"] == {}


def test_existing_solar_table_gets_annotation_column(tmp_path):
    tmp_path.mkdir(exist_ok=True)
    with sqlite3.connect(tmp_path / "pinboard.sqlite3") as db:
        db.execute("""CREATE TABLE solar_checks (
            id TEXT PRIMARY KEY, photo_id TEXT NOT NULL, captured_at TEXT NOT NULL,
            capture_time_source TEXT NOT NULL, time_uncertainty_minutes INTEGER NOT NULL,
            object_height REAL NOT NULL, shadow_length REAL NOT NULL,
            shadow_azimuth_deg REAL, direction_source TEXT, tolerance_deg REAL NOT NULL,
            results TEXT NOT NULL, created_at TEXT NOT NULL)""")
    store = Store(tmp_path)
    try:
        columns = {row["name"] for row in store.conn.execute("PRAGMA table_info(solar_checks)")}
        assert "annotation" in columns
    finally:
        store.close()
