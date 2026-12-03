"""Derived, non-authoritative comparison of a photo's location candidates."""

from __future__ import annotations

from collections import defaultdict
from typing import Any

from .clues import distance_km


def _distance(first: dict[str, Any], second: dict[str, Any]) -> float:
    return distance_km((first["latitude"], first["longitude"]),
                       (second["latitude"], second["longitude"]))


def compare_photo_locations(snapshot: dict[str, Any]) -> list[dict[str, Any]]:
    """Order candidates for review; never update evidence or human decisions.

    This is a triage order based on distinct evidence *types*, not a calibrated
    location probability. Geographic distances show spatial separation only:
    a Wikipedia article can describe a landmark rather than the camera site.
    """
    locations_by_photo: dict[str, list[dict[str, Any]]] = defaultdict(list)
    checks_by_photo: dict[str, list[dict[str, Any]]] = defaultdict(list)
    for location in snapshot["locations"]:
        locations_by_photo[location["photo_id"]].append(location)
    for check in snapshot.get("solar_checks", []):
        checks_by_photo[check["photo_id"]].append(check)

    comparisons: list[dict[str, Any]] = []
    for photo in snapshot["photos"]:
        photo_id = photo["id"]
        locations = locations_by_photo[photo_id]
        gps = [loc for loc in locations if loc["method"] == "exif"]
        model = [loc for loc in locations if loc["method"] == "geoclip"]
        checks = checks_by_photo[photo_id]
        latest_check = max(checks, key=lambda item: (item["created_at"], item["id"])) if checks else None
        solar_results = {row["location_id"]: row for row in latest_check["results"]} if latest_check else {}
        candidates: list[dict[str, Any]] = []
        for location in locations:
            method = location["method"]
            gps_distance = (round(min(_distance(location, candidate) for candidate in gps), 3)
                            if gps and method != "exif" else None)
            model_distance = (round(min(_distance(location, candidate) for candidate in model), 3)
                              if model and method != "geoclip" else None)
            solar = solar_results.get(location["id"])
            source_review = location.get("source_visual_clue_review_status")
            source_types = set()
            if method == "exif":
                source_types.add("EXIF GPS")
            elif method == "geoclip":
                source_types.add("GeoCLIP")
            elif method in {"ocr_wikipedia", "visual_wikipedia"} and source_review not in {"rejected", "missing"}:
                source_types.add("Wikipedia place clue")
            if method != "exif" and gps_distance is not None and gps_distance <= 1:
                source_types.add("near EXIF GPS")
            if method != "geoclip" and model_distance is not None and model_distance <= 1:
                source_types.add("near GeoCLIP alternative")
            if solar and solar["status"] == "within_tolerance":
                source_types.add("directional shadow check")

            concerns = []
            if source_review in {"rejected", "missing"}:
                concerns.append(f"Visual clue source {source_review}")
            if solar and solar["status"] in {"outside_tolerance", "sun_below_horizon"}:
                concerns.append(f"Latest shadow check: {solar['status'].replace('_', ' ')}")
            if method != "exif" and gps_distance is not None and gps_distance > 25:
                concerns.append("More than 25 km from EXIF GPS candidate")
            if method != "geoclip" and model_distance is not None and model_distance > 25:
                concerns.append("More than 25 km from every GeoCLIP alternative")
            candidates.append({
                "location_id": location["id"], "source_types": sorted(source_types),
                "source_concerns": concerns, "source_review_status": source_review,
                "gps_distance_km": gps_distance, "model_distance_km": model_distance,
                "solar_check_id": latest_check["id"] if latest_check else None,
                "solar_result": solar, "solar_compared": solar is not None,
                "model_score": location["score"] if method == "geoclip" else None,
            })
        original_order = {loc["id"]: index for index, loc in enumerate(locations)}
        candidates.sort(key=lambda row: (-len(row["source_types"]), len(row["source_concerns"]),
                                         original_order[row["location_id"]]))
        for rank, candidate in enumerate(candidates, 1):
            candidate["review_order"] = rank
        comparisons.append({"photo_id": photo_id, "candidates": candidates,
                            "latest_solar_check_id": latest_check["id"] if latest_check else None})
    return comparisons
