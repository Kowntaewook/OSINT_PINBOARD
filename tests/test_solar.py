import math
from datetime import datetime, timezone

from osint_pinboard import solar
from osint_pinboard.solar import circular_difference, solar_position


def test_solar_position_and_circular_angles():
    noon = datetime(2026, 6, 21, 12, tzinfo=timezone.utc)
    azimuth, elevation = solar_position(noon, 51.5, 0)
    assert 175 < azimuth < 185
    assert 60 < elevation < 63
    assert circular_difference(359, 1) == 2
    assert circular_difference(1, 359) == 2


def test_shadow_comparison_wraps_north_and_keeps_elevation_only_distinct(monkeypatch):
    monkeypatch.setattr(solar, "solar_position", lambda instant, latitude, longitude: (181, 45))
    check = {"captured_at": "2026-06-21T12:00:00+00:00", "time_uncertainty_minutes": 0,
             "object_height": 1, "shadow_length": 1, "shadow_azimuth_deg": 359, "tolerance_deg": 3}
    location = {"id": "candidate", "latitude": 51.5, "longitude": 0}
    result = solar.compare_shadow(check, location)
    assert result["status"] == "within_tolerance"
    assert result["azimuth_error_deg"] == 2
    check["shadow_azimuth_deg"] = None
    assert solar.compare_shadow(check, location)["status"] == "elevation_only"


def test_shadow_comparison_finds_capture_time_between_coarse_samples():
    actual = datetime(2026, 6, 21, 12, 2, 30, tzinfo=timezone.utc)
    azimuth, elevation = solar_position(actual, 0, 0)
    check = {"captured_at": "2026-06-21T12:00:00+00:00", "time_uncertainty_minutes": 5,
             "object_height": 1, "shadow_length": 1 / math.tan(math.radians(elevation)),
             "shadow_azimuth_deg": (azimuth + 180) % 360, "tolerance_deg": 1}
    location = {"id": "equator", "latitude": 0, "longitude": 0}
    result = solar.compare_shadow(check, location)
    assert result["status"] == "within_tolerance"
    assert result["error_deg"] <= 0.001
    assert result["sampled_at"] == actual.isoformat()
