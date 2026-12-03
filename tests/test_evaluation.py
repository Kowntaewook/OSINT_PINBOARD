from scripts.evaluate_geoclip import summarize
from scripts.evaluate_visual import summarize as summarize_visual


def test_holdout_summary_uses_separate_scene_groups_and_nearest_rank_p90():
    rows = [
        {"status": "ok", "environment": "natural", "top1_km": 1, "top5_km": 0.5},
        {"status": "ok", "environment": "natural", "top1_km": 1200, "top5_km": 900},
        {"status": "ok", "environment": "night", "top1_km": 100, "top5_km": 20},
        {"status": "error", "environment": "night"},
    ]
    summary = summarize(rows)
    assert summary["total"] == 4 and summary["ok"] == 3
    assert summary["top1_p90_nearest_rank_km"] == 1200
    assert summary["top1_over_1000_km"] == 1
    assert summary["top1_hit_rate_all"]["25_km"] == 0.25
    assert summary["return_rate_all"] == 0.75
    assert summary["by_environment"]["natural"]["total"] == 2
    assert summary["by_environment"]["night"]["error"] == 1


def test_visual_summary_excludes_ambiguous_labels():
    rows = [{"status": "ok", "text_expected": True, "text_detected": True,
             "expected_texts": ["LONGEST POWE"], "expected_text_hits": ["LONGEST POWE"],
             "building_expected": True, "building_detected": True},
            {"status": "ok", "text_expected": None, "text_detected": True,
             "expected_texts": [], "expected_text_hits": [],
             "building_expected": None, "building_detected": False}]
    summary = summarize_visual(rows)
    assert summary["expected_string_hits"] == 1
    assert summary["text_presence_evaluable"] == 1
    assert summary["building_presence_correct"] == 1
    assert summary["building_presence_evaluable"] == 1
