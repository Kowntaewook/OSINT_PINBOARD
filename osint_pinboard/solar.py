"""Approximate solar-position comparison for an investigator's shadow measurements.

The NOAA fractional-year equations are accurate enough for screening location
candidates. A match here is not proof of a camera position or capture time.
"""

from __future__ import annotations

import math
from datetime import datetime, timedelta, timezone


def capture_instant(value: str) -> datetime:
    try:
        instant = datetime.fromisoformat(value.replace("Z", "+00:00"))
    except ValueError as exc:
        raise ValueError("Capture time must be an ISO 8601 date and time with a UTC offset") from exc
    if instant.tzinfo is None or instant.utcoffset() is None:
        raise ValueError("Capture time must include a UTC offset")
    return instant.astimezone(timezone.utc)


def solar_position(instant: datetime, latitude: float, longitude: float) -> tuple[float, float]:
    """Return (azimuth clockwise from true north, elevation), in degrees."""
    instant = instant.astimezone(timezone.utc)
    days = 366 if instant.year % 4 == 0 and (instant.year % 100 != 0 or instant.year % 400 == 0) else 365
    minutes = instant.hour * 60 + instant.minute + instant.second / 60 + instant.microsecond / 60_000_000
    gamma = 2 * math.pi / days * (instant.timetuple().tm_yday - 1 + (minutes / 60 - 12) / 24)
    equation_of_time = 229.18 * (0.000075 + 0.001868 * math.cos(gamma)
        - 0.032077 * math.sin(gamma) - 0.014615 * math.cos(2 * gamma)
        - 0.040849 * math.sin(2 * gamma))
    declination = (0.006918 - 0.399912 * math.cos(gamma) + 0.070257 * math.sin(gamma)
        - 0.006758 * math.cos(2 * gamma) + 0.000907 * math.sin(2 * gamma)
        - 0.002697 * math.cos(3 * gamma) + 0.00148 * math.sin(3 * gamma))
    hour_angle = math.radians(((minutes + equation_of_time + 4 * longitude) / 4 - 180 + 180) % 360 - 180)
    lat = math.radians(latitude)
    cos_zenith = math.sin(lat) * math.sin(declination) + math.cos(lat) * math.cos(declination) * math.cos(hour_angle)
    elevation = 90 - math.degrees(math.acos(max(-1.0, min(1.0, cos_zenith))))
    azimuth = (math.degrees(math.atan2(math.sin(hour_angle),
        math.cos(hour_angle) * math.sin(lat) - math.tan(declination) * math.cos(lat))) + 180) % 360
    return azimuth, elevation


def circular_difference(a: float, b: float) -> float:
    return abs((a - b + 180) % 360 - 180)


def compare_shadow(check: dict, location: dict) -> dict:
    """Compare a persisted measurement with one location candidate."""
    center = capture_instant(check["captured_at"])
    uncertainty = check["time_uncertainty_minutes"]
    measured_elevation = math.degrees(math.atan2(check["object_height"], check["shadow_length"]))
    observed_azimuth = check["shadow_azimuth_deg"]
    best = None

    def consider(instant: datetime) -> None:
        nonlocal best
        azimuth, elevation = solar_position(instant, location["latitude"], location["longitude"])
        if elevation <= 0:
            return
        elevation_error = abs(elevation - measured_elevation)
        shadow_azimuth = (azimuth + 180) % 360
        azimuth_error = circular_difference(shadow_azimuth, observed_azimuth) if observed_azimuth is not None else None
        error = max(elevation_error, azimuth_error or 0)
        if best is None or error < best[0]:
            best = (error, instant, azimuth, elevation, shadow_azimuth, elevation_error, azimuth_error)

    # Scan the full uncertainty window, then refine around its best minute. A
    # five-minute grid can falsely reject a correct candidate at tight tolerance.
    for offset in range(-uncertainty, uncertainty + 1):
        consider(center + timedelta(minutes=offset))
    if best is not None and uncertainty:
        lower = center - timedelta(minutes=uncertainty)
        upper = center + timedelta(minutes=uncertainty)
        start = max(lower, best[1] - timedelta(minutes=1))
        end = min(upper, best[1] + timedelta(minutes=1))
        seconds = int((end - start).total_seconds())
        for offset in range(seconds + 1):
            consider(start + timedelta(seconds=offset))
    if best is None:
        return {"location_id": location["id"], "status": "sun_below_horizon",
                "measured_elevation_deg": round(measured_elevation, 3), "error_deg": None}
    error, instant, azimuth, elevation, shadow_azimuth, elevation_error, azimuth_error = best
    status = ("elevation_only" if observed_azimuth is None else "within_tolerance") if error <= check["tolerance_deg"] else "outside_tolerance"
    return {"location_id": location["id"], "status": status,
            "sampled_at": instant.isoformat(), "solar_azimuth_deg": round(azimuth, 3),
            "solar_elevation_deg": round(elevation, 3), "predicted_shadow_azimuth_deg": round(shadow_azimuth, 3),
            "measured_elevation_deg": round(measured_elevation, 3), "elevation_error_deg": round(elevation_error, 3),
            "azimuth_error_deg": round(azimuth_error, 3) if azimuth_error is not None else None,
            "error_deg": round(error, 3)}
