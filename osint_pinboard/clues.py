"""Bounded, operator-initiated place-name lookup for photo OCR clues."""

from __future__ import annotations

import math
import re
from difflib import SequenceMatcher
from typing import Any
from urllib.parse import quote, urlencode

from .providers import fetch_json


def ocr_phrases(text: str) -> list[str]:
    phrases: list[str] = []
    seen: set[str] = set()
    for line in text.splitlines():
        phrase = re.sub(r"\s+", " ", line).strip(" \t.,:;!?|/\\-—_[](){}")
        if not 3 <= len(phrase) <= 80 or not any(char.isalpha() for char in phrase):
            continue
        key = phrase.casefold()
        if key not in seen:
            seen.add(key)
            phrases.append(phrase)
        if len(phrases) == 5:
            break
    return phrases


def search_wikipedia_places(phrase: str) -> list[dict[str, Any]]:
    """Return article coordinates only when the title resembles the OCR line."""
    language = "ko" if re.search(r"[가-힣]", phrase) else "en"
    parameters = urlencode({"action": "query", "generator": "search", "gsrsearch": phrase,
                            "gsrlimit": 10, "gsrnamespace": 0, "prop": "coordinates",
                            "colimit": 10, "format": "json"})
    query_url = f"https://{language}.wikipedia.org/w/api.php?{parameters}"
    data = fetch_json(query_url)
    pages = data.get("query", {}).get("pages", {}) if isinstance(data, dict) else {}
    if not isinstance(pages, dict):
        return []
    matches: list[dict[str, Any]] = []
    for page in sorted(pages.values(), key=lambda item: item.get("index", 999) if isinstance(item, dict) else 999):
        if not isinstance(page, dict):
            continue
        title = page.get("title")
        coordinates = page.get("coordinates")
        if not isinstance(title, str) or not isinstance(coordinates, list) or not coordinates:
            continue
        similarity = SequenceMatcher(None, phrase.casefold(), title.casefold()).ratio()
        if similarity < 0.72:
            continue
        try:
            latitude = float(coordinates[0]["lat"])
            longitude = float(coordinates[0]["lon"])
        except (KeyError, TypeError, ValueError, IndexError):
            continue
        if not (math.isfinite(latitude) and math.isfinite(longitude) and
                -90 <= latitude <= 90 and -180 <= longitude <= 180):
            continue
        matches.append({
            "latitude": latitude, "longitude": longitude, "title": title,
            "ocr_phrase": phrase, "title_similarity": round(similarity, 3),
            "source_url": f"https://{language}.wikipedia.org/wiki/{quote(title.replace(' ', '_'))}",
            "query_url": query_url,
        })
    return matches[:3]


def distance_km(first: tuple[float, float], second: tuple[float, float]) -> float:
    lat_a, lon_a = map(math.radians, first)
    lat_b, lon_b = map(math.radians, second)
    delta_lat, delta_lon = lat_b - lat_a, lon_b - lon_a
    arc = math.sin(delta_lat / 2) ** 2 + math.cos(lat_a) * math.cos(lat_b) * math.sin(delta_lon / 2) ** 2
    return 12742 * math.asin(min(1.0, math.sqrt(arc)))
