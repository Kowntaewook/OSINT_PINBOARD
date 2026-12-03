"""Approximate offline place labels from the bundled GeoNames city index."""

from __future__ import annotations

import csv
import gzip
import math
from bisect import bisect_left
from functools import lru_cache
from pathlib import Path


DATA_FILE = Path(__file__).with_name("data") / "cities15000.tsv.gz"
EARTH_RADIUS_KM = 6371.0088
KM_PER_LATITUDE_DEGREE = EARTH_RADIUS_KM * math.pi / 180


@lru_cache(maxsize=1)
def _cities() -> tuple[tuple[float, ...], tuple[tuple, ...]]:
    rows = []
    with gzip.open(DATA_FILE, "rt", encoding="utf-8", newline="") as source:
        for geoname_id, name, latitude, longitude, region, country in csv.reader(source, delimiter="\t"):
            rows.append((float(latitude), float(longitude), name, region, country, geoname_id))
    rows.sort(key=lambda row: row[0])
    return tuple(row[0] for row in rows), tuple(rows)


def _distance_km(latitude: float, longitude: float, city: tuple) -> float:
    lat_delta = math.radians(city[0] - latitude)
    lon_delta = math.radians(city[1] - longitude)
    a = math.sin(lat_delta / 2) ** 2 + math.cos(math.radians(latitude)) * math.cos(math.radians(city[0])) * math.sin(lon_delta / 2) ** 2
    return 2 * EARTH_RADIUS_KM * math.asin(min(1.0, math.sqrt(a)))


@lru_cache(maxsize=4096)
def nearest_place(latitude: float, longitude: float) -> dict:
    """Find the nearest listed city center; this is not reverse geocoding of an address."""
    if not (math.isfinite(latitude) and math.isfinite(longitude) and -90 <= latitude <= 90 and -180 <= longitude <= 180):
        raise ValueError("Coordinates out of range")
    latitudes, cities = _cities()
    left = bisect_left(latitudes, latitude) - 1
    right = left + 1
    closest = None
    best = math.inf
    while left >= 0 or right < len(cities):
        left_delta = abs(latitudes[left] - latitude) if left >= 0 else math.inf
        right_delta = abs(latitudes[right] - latitude) if right < len(cities) else math.inf
        if min(left_delta, right_delta) * KM_PER_LATITUDE_DEGREE > best:
            break
        if left_delta <= right_delta:
            city = cities[left]
            left -= 1
        else:
            city = cities[right]
            right += 1
        distance = _distance_km(latitude, longitude, city)
        if distance < best:
            closest, best = city, distance
    assert closest is not None
    name, region, country, geoname_id = closest[2:]
    return {
        "name": name,
        "region": region,
        "country": country,
        "display_name": ", ".join(part for part in (name, region, country) if part),
        "distance_km": round(best, 1),
        "source": "GeoNames cities15000",
        "source_url": f"https://www.geonames.org/{geoname_id}/",
    }
