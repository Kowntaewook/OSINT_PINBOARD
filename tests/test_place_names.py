"""Nearby city labels provide context without changing location evidence."""

from __future__ import annotations

import io

import pytest
from PIL import Image

from osint_pinboard.place_names import nearest_place
from osint_pinboard.service import Pinboard


def test_nearest_listed_city_for_kamakura_candidate():
    place = nearest_place(35.32080, 139.55168)
    assert place["display_name"] == "Kamakura, Kanagawa, Japan"
    assert place["distance_km"] == pytest.approx(1.2, abs=0.1)
    assert place["source_url"] == "https://www.geonames.org/1860672/"


@pytest.mark.parametrize("latitude,longitude", [(91, 0), (0, -181), (float("nan"), 0)])
def test_invalid_coordinates_are_rejected(latitude, longitude):
    with pytest.raises(ValueError):
        nearest_place(latitude, longitude)


def test_snapshot_adds_city_context_without_changing_stored_candidate(tmp_path, monkeypatch):
    monkeypatch.setattr("osint_pinboard.service.plonk_available", lambda: False)
    buffer = io.BytesIO()
    Image.new("RGB", (32, 32), "#777777").save(buffer, format="JPEG")
    board = Pinboard(tmp_path)
    try:
        case = board.store.create_case("Location context")
        photo = board.add_photo(case["id"], "sample.jpg", buffer.getvalue())
        candidate = board.store.add_location(photo["id"], 35.32080, 139.55168,
                                             "manual", "Unverified candidate")
        shown = board.snapshot(case["id"])["locations"][0]
        stored = board.store.get_location(candidate["id"])
        assert shown["nearby_place"]["name"] == "Kamakura"
        assert shown["review_status"] == stored["review_status"] == "unreviewed"
        assert "nearby_place" not in stored
    finally:
        board.close()
