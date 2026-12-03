from copy import deepcopy

from osint_pinboard.location_evidence import compare_photo_locations


def test_comparison_orders_distinct_signals_without_changing_reviews():
    snapshot = {
        "photos": [{"id": "photo"}],
        "locations": [
            {"id": "gps", "photo_id": "photo", "method": "exif", "latitude": 37, "longitude": 127,
             "score": None, "review_status": "unreviewed", "evidence": {}},
            {"id": "model-a", "photo_id": "photo", "method": "geoclip", "latitude": 37.001,
             "longitude": 127, "score": 0.8, "review_status": "unreviewed", "evidence": {}},
            {"id": "model-b", "photo_id": "photo", "method": "geoclip", "latitude": 37.002,
             "longitude": 127, "score": 0.7, "review_status": "unreviewed", "evidence": {}},
            {"id": "wiki", "photo_id": "photo", "method": "visual_wikipedia", "latitude": 37.001,
             "longitude": 127.001, "score": None, "review_status": "confirmed",
             "source_visual_clue_review_status": "rejected", "evidence": {"visual_clue_id": "clue"}},
            {"id": "far", "photo_id": "photo", "method": "ocr_wikipedia", "latitude": 10,
             "longitude": 10, "score": None, "review_status": "unreviewed", "evidence": {}},
        ],
        "solar_checks": [{"id": "check", "photo_id": "photo", "created_at": "2026-01-01T00:00:00Z",
                          "results": [{"location_id": "gps", "status": "within_tolerance", "sampled_at": "2026-01-01T00:00:00Z"},
                                      {"location_id": "wiki", "status": "outside_tolerance"}]}],
    }
    original = deepcopy(snapshot)
    comparison = compare_photo_locations(snapshot)[0]
    assert snapshot == original
    rows = {row["location_id"]: row for row in comparison["candidates"]}
    assert rows["gps"]["review_order"] == 1
    assert rows["gps"]["gps_distance_km"] is None
    assert rows["model-a"]["model_distance_km"] is None
    assert rows["gps"]["source_types"] == ["EXIF GPS", "directional shadow check", "near model alternative"]
    assert "Visual clue source rejected" in rows["wiki"]["source_concerns"]
    assert rows["wiki"]["solar_result"]["status"] == "outside_tolerance"
    assert rows["far"]["gps_distance_km"] > 25
    assert rows["far"]["model_distance_km"] > 25
    assert rows["far"]["solar_check_id"] == "check" and not rows["far"]["solar_compared"]
    assert rows["model-a"]["source_types"].count("GeoCLIP") == 1


def test_comparison_returns_empty_photo_and_uses_latest_check_only():
    snapshot = {"photos": [{"id": "empty"}, {"id": "photo"}], "locations": [
        {"id": "point", "photo_id": "photo", "method": "manual", "latitude": 0, "longitude": 0,
         "score": None, "evidence": {}, "review_status": "unreviewed"}],
        "solar_checks": [
            {"id": "old", "photo_id": "photo", "created_at": "2025-01-01", "results": [{"location_id": "point", "status": "within_tolerance"}]},
            {"id": "new", "photo_id": "photo", "created_at": "2026-01-01", "results": []},
        ]}
    empty, photo = compare_photo_locations(snapshot)
    assert empty["candidates"] == []
    assert photo["latest_solar_check_id"] == "new"
    assert photo["candidates"][0]["solar_result"] is None


def test_latest_model_batch_supersedes_old_candidates_without_erasing_audit():
    snapshot = {"photos": [{"id": "p", "entity_id": "entity"}], "locations": [
        {"id": "old", "photo_id": "p", "method": "geoclip", "latitude": 1, "longitude": 1,
         "score": .9, "evidence": {"prediction_batch_id": "old"}},
        {"id": "new", "photo_id": "p", "method": "geoclip", "latitude": 50, "longitude": 50,
         "score": .1, "evidence": {"prediction_batch_id": "new"}},
        {"id": "clue", "photo_id": "p", "method": "manual", "latitude": 1, "longitude": 1,
         "score": None, "evidence": {}},
    ], "runs": [{"id": "run", "subject_id": "entity", "provider": "geoclip", "status": "ok",
                 "message": "1 candidates; batch=new", "started_at": "2026-01-01", "finished_at": "2026-01-01"}]}
    result = compare_photo_locations(snapshot)[0]
    rows = {row["location_id"]: row for row in result["candidates"]}
    assert result["latest_model_run_id"] == "run"
    assert rows["old"]["source_types"] == []
    assert "Superseded model run; retained for audit" in rows["old"]["source_concerns"]
    assert rows["clue"]["model_distance_km"] > 1000


def test_empty_latest_model_run_abstains_despite_historic_candidates():
    snapshot = {"photos": [{"id": "p", "entity_id": "entity"}], "locations": [
        {"id": "old", "photo_id": "p", "method": "geoclip", "latitude": 1, "longitude": 1,
         "score": .9, "evidence": {"prediction_batch_id": "old"}}],
        "runs": [{"id": "run", "subject_id": "entity", "provider": "geoclip", "status": "empty",
                  "message": "0 candidates; batch=new", "started_at": "2026-01-01", "finished_at": "2026-01-01"}]}
    result = compare_photo_locations(snapshot)[0]
    assert result["latest_model_status"] == "empty"
    assert result["candidates"][0]["source_types"] == []


def test_plonk_and_geoclip_share_one_model_proximity_signal():
    snapshot = {"photos": [{"id": "p", "entity_id": "entity"}], "locations": [
        {"id": "g", "photo_id": "p", "method": "geoclip", "latitude": 50, "longitude": 20,
         "score": .2, "evidence": {}},
        {"id": "p1", "photo_id": "p", "method": "plonk", "latitude": 50.001, "longitude": 20,
         "score": None, "evidence": {}},
        {"id": "manual", "photo_id": "p", "method": "manual", "latitude": 50.0005,
         "longitude": 20, "score": None, "evidence": {}},
    ], "runs": []}
    rows = {row["location_id"]: row for row in compare_photo_locations(snapshot)[0]["candidates"]}
    assert rows["g"]["source_types"] == ["GeoCLIP"]
    assert rows["p1"]["source_types"] == ["PLONK"]
    assert rows["manual"]["source_types"] == ["near model alternative"]
