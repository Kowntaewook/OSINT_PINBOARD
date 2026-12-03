"""Bounded public place lookups from investigator-selected photo phrases."""

from __future__ import annotations

import math
from difflib import SequenceMatcher
from urllib.parse import quote, urlencode

from .providers import ProviderError, fetch_json
from .social import POST_URI, _match_phrase


def map_search_links(phrase: str) -> dict[str, str]:
    """Open a live map search; no third-party map content is copied into the case."""
    return {
        "google_maps": "https://www.google.com/maps/search/?" + urlencode({"api": 1, "query": phrase}),
        "openstreetmap": "https://www.openstreetmap.org/search?" + urlencode({"query": phrase}),
    }


def social_search_links(phrase: str) -> dict[str, str]:
    """Open platform search pages; these links do not claim an account match."""
    return {
        "x": "https://x.com/search?" + urlencode({"q": phrase, "f": "live"}),
        "instagram": "https://www.instagram.com/explore/search/keyword/?" + urlencode({"q": phrase}),
        "facebook": "https://www.facebook.com/search/posts/?" + urlencode({"q": phrase}),
        "bluesky": "https://bsky.app/search?" + urlencode({"q": phrase}),
    }


def search_osm_places(phrase: str) -> list[dict]:
    """Search OSM's global Photon index; an object point is not a photo GPS fix."""
    query_url = "https://photon.komoot.io/api/?" + urlencode({"q": phrase, "limit": 8})
    data = fetch_json(query_url)
    if not isinstance(data, dict) or not isinstance(data.get("features"), list):
        raise ProviderError("Unexpected Photon response")
    matches = []
    seen = set()
    for item in data["features"][:8]:
        if not isinstance(item, dict):
            continue
        props = item.get("properties")
        geometry = item.get("geometry")
        if not isinstance(props, dict) or not isinstance(geometry, dict):
            continue
        name, osm_type, osm_id = props.get("name"), props.get("osm_type"), props.get("osm_id")
        coords = geometry.get("coordinates")
        if (not isinstance(name, str) or not isinstance(coords, list) or len(coords) < 2
                or osm_type not in {"N", "W", "R"} or type(osm_id) is not int or osm_id < 1):
            continue
        similarity = SequenceMatcher(None, phrase.casefold(), name.casefold()).ratio()
        if similarity < 0.72:
            continue
        try:
            longitude, latitude = float(coords[0]), float(coords[1])
        except (ValueError, TypeError):
            continue
        if not (math.isfinite(latitude) and math.isfinite(longitude) and
                -90 <= latitude <= 90 and -180 <= longitude <= 180):
            continue
        object_type = {"N": "node", "W": "way", "R": "relation"}[osm_type]
        source_url = f"https://www.openstreetmap.org/{object_type}/{osm_id}"
        if source_url in seen:
            continue
        seen.add(source_url)
        matches.append({"latitude": latitude, "longitude": longitude, "title": name,
                        "query_phrase": phrase, "title_similarity": round(similarity, 3),
                        "source_url": source_url, "query_url": query_url,
                        "osm_type": object_type, "osm_id": osm_id,
                        "osm_key": props.get("osm_key"), "osm_value": props.get("osm_value"),
                        "country": props.get("country"), "city": props.get("city"),
                        "extent": props.get("extent")})
        if len(matches) == 3:
            break
    return matches


def search_bluesky_place_mentions(phrase: str) -> list[dict]:
    """Return public post links only. A mention supplies no camera coordinate."""
    query_url = "https://public.api.bsky.app/xrpc/app.bsky.feed.searchPosts?" + urlencode({
        "q": phrase, "limit": 10, "sort": "latest",
    })
    data = fetch_json(query_url, empty_statuses=(400, 404))
    if data is None:
        return []
    if not isinstance(data, dict) or not isinstance(data.get("posts"), list):
        raise ProviderError("Unexpected Bluesky search response")
    matches = []
    seen = set()
    for post in data["posts"][:10]:
        if not isinstance(post, dict):
            continue
        uri = str(post.get("uri") or "")
        parsed = POST_URI.fullmatch(uri)
        author = post.get("author")
        record = post.get("record")
        if (not parsed or not isinstance(author, dict) or
                author.get("did") != parsed.group("did") or
                not isinstance(record, dict) or not isinstance(record.get("text"), str) or
                uri in seen or not _match_phrase(record["text"], phrase)):
            continue
        seen.add(uri)
        matches.append({"source_url": f"https://bsky.app/profile/{quote(parsed.group('did'))}/post/{parsed.group('rkey')}",
                        "post_uri": uri, "account_handle": str(author.get("handle") or ""),
                        "excerpt": record["text"][:500], "query_phrase": phrase,
                        "query_url": query_url})
        if len(matches) == 5:
            break
    return matches


