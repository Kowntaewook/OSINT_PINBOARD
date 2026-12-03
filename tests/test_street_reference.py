"""Street reference retrieval stores camera coordinates only as review leads."""

from __future__ import annotations

import io

import pytest
from PIL import Image

from osint_pinboard import street_reference
from osint_pinboard.service import Pinboard


def _image_bytes() -> bytes:
    buffer = io.BytesIO()
    Image.new("RGB", (32, 32), "#777777").save(buffer, format="JPEG")
    return buffer.getvalue()


def test_panoramax_search_reads_thumb_asset_and_bounds_query(monkeypatch):
    captured = []

    def fake_fetch(url, **kwargs):
        captured.append(url)
        return {"features": [{"id": "sample-1", "collection": "walk",
                              "geometry": {"type": "Point", "coordinates": [2.351, 48.857]},
                              "assets": {"thumb": {"href": "https://panoramax.ign.fr/derivates/sample-1/thumb.jpg"}},
                              "links": [{"rel": "self", "href": "https://panoramax.ign.fr/api/pictures/sample-1"}],
                              "properties": {"datetime": "2026-01-02T00:00:00Z", "license": "CC-BY-SA-4.0"}}]}

    monkeypatch.setattr(street_reference, "fetch_json", fake_fetch)
    items, url = street_reference.search_panoramax(48.8566, 2.3522, 2)
    assert captured == [url] and "bbox=" in url and "limit=24" in url
    assert items[0]["thumbnail_url"].endswith("/thumb.jpg")
    assert items[0]["latitude"] == 48.857 and items[0]["license"] == "CC-BY-SA-4.0"
    with pytest.raises(ValueError):
        street_reference.search_panoramax(48.8, 2.3, 11)
    for unsafe in ["http://panoramax.ign.fr/p.jpg", "https://panoramax.ign.fr.evil.test/p.jpg",
                   "https://127.0.0.1/p.jpg", "https://panoramax.ign.fr:8443/p.jpg"]:
        assert not street_reference._allowed_asset_url(unsafe)


def test_street_match_is_unreviewed_and_duplicate_source_is_not_readded(tmp_path, monkeypatch):
    monkeypatch.setattr("osint_pinboard.service.plonk_available", lambda: False)
    monkeypatch.setattr("osint_pinboard.service.megaloc_available", lambda: True)
    reference = {"item_id": "sample-1", "collection": "walk", "latitude": 48.857,
                 "longitude": 2.351, "thumbnail_url": "https://panoramax.ign.fr/derivates/sample-1/thumb.jpg",
                 "source_url": "https://panoramax.ign.fr/api/pictures/sample-1", "license": "CC-BY-SA-4.0",
                 "captured_at": "2026-01-02T00:00:00Z"}
    monkeypatch.setattr("osint_pinboard.service.search_panoramax", lambda *args: ([reference], "https://api.panoramax.xyz/api/search?bbox=..."))
    monkeypatch.setattr("osint_pinboard.service.download_thumbnail", lambda url: _image_bytes())
    monkeypatch.setattr("osint_pinboard.service.rank_with_megaloc", lambda query, paths: {
        "similarities": [0.81], "model": "gberton/MegaLoc", "model_code_sha256": "a" * 64,
        "model_weight_sha256": "b" * 64})
    board = Pinboard(tmp_path)
    try:
        case = board.store.create_case("Street comparison")
        photo = board.add_photo(case["id"], "photo.jpg", _image_bytes())
        anchor = board.store.add_location(photo["id"], 48.8566, 2.3522, "manual", "Candidate")
        first = board.search_street_references(photo["id"], anchor["id"], 2)
        second = board.search_street_references(photo["id"], anchor["id"], 2)
        assert first["status"] == "ok" and len(first["locations"]) == 1
        assert second["status"] == "ok" and second["locations"] == []
        lead = first["locations"][0]
        assert lead["method"] == "street_reference" and lead["review_status"] == "unreviewed"
        assert lead["evidence"]["reference_latitude"] == 48.857
        assert lead["evidence"]["cosine_similarity"] == 0.81
        assert "not verified query camera position" in lead["evidence"]["note"]
        board.store.set_location_review(anchor["id"], "rejected")
        snapshot = board.snapshot(case["id"])
        derived = next(item for item in snapshot["locations"] if item["id"] == lead["id"])
        comparison = next(item for item in snapshot["location_comparisons"][0]["candidates"]
                          if item["location_id"] == lead["id"])
        assert derived["source_location_review_status"] == "rejected"
        assert board.store.get_location(lead["id"])["source_location_review_status"] == "rejected"
        assert "Street image match" not in comparison["source_types"]
        assert "Search location source rejected" in comparison["source_concerns"]
        assert derived["review_status"] == "unreviewed"
    finally:
        board.close()
