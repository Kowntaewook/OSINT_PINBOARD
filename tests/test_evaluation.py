from scripts.evaluate_geoclip import summarize


def test_distance_thresholds_use_unrounded_values():
    rows = [
        {"status": "ok", "top1_km": 1.0004, "top5_km": 0.4999},
        {"status": "ok", "top1_km": 1.0064, "top5_km": 1.0004},
        {"status": "error"},
    ]
    result = summarize(rows)
    assert result["top1_median_km"] == 1.003
    assert result["top1_hits"]["1_km"] == 0
    assert result["top5_hits"]["1_km"] == 1
    assert result["error"] == 1
