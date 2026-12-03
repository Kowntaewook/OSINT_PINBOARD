"""Bounded Panoramax reference retrieval for local MegaLoc comparison."""

from __future__ import annotations

import io
import ipaddress
import json
import math
import os
import subprocess
import sys
from pathlib import Path
from urllib.parse import urlencode, urlsplit

import httpx
from PIL import Image

from .providers import ProviderError, USER_AGENT, fetch_json


PANORAMAX_API = "https://api.panoramax.xyz/api/search"
MAX_REFERENCE_IMAGES = 24
MAX_THUMBNAIL_BYTES = 2_000_000
DEFAULT_ASSET_HOSTS = {"api.panoramax.xyz", "panoramax.openstreetmap.fr",
                       "panoramax.ign.fr", "geovisio.panoramax.fr"}


def megaloc_available() -> bool:
    repo_value = os.environ.get("OSINT_PINBOARD_MEGALOC_REPO", "").strip()
    weights_value = os.environ.get("OSINT_PINBOARD_MEGALOC_WEIGHTS", "").strip()
    if not repo_value or not weights_value:
        return False
    repo = Path(repo_value)
    weights = Path(weights_value)
    return (repo.is_dir() and (repo / "megaloc_model.py").is_file() and
            weights.is_file() and weights.suffix == ".safetensors")


def _bbox(latitude: float, longitude: float, radius_km: float) -> str:
    if not all(math.isfinite(value) for value in (latitude, longitude, radius_km)):
        raise ValueError("Invalid reference search bounds")
    if not (-85 <= latitude <= 85 and -180 <= longitude <= 180 and 0.2 <= radius_km <= 10):
        raise ValueError("Street-reference search needs a candidate within 85° latitude and 0.2–10 km radius")
    delta_lat = radius_km / 111.2
    delta_lon = radius_km / (111.2 * math.cos(math.radians(latitude)))
    if longitude - delta_lon < -180 or longitude + delta_lon > 180:
        raise ValueError("Search region crosses the antimeridian")
    return ",".join(f"{value:.6f}" for value in
                    (longitude - delta_lon, latitude - delta_lat,
                     longitude + delta_lon, latitude + delta_lat))


def search_panoramax(latitude: float, longitude: float, radius_km: float) -> tuple[list[dict], str]:
    """Send only the operator-selected area to the federated STAC catalog."""
    query_url = PANORAMAX_API + "?" + urlencode({
        "bbox": _bbox(latitude, longitude, radius_km), "limit": MAX_REFERENCE_IMAGES,
    })
    data = fetch_json(query_url, max_bytes=1_000_000)
    if not isinstance(data, dict) or not isinstance(data.get("features"), list):
        raise ProviderError("Unexpected Panoramax search response")
    items = []
    seen = set()
    for feature in data["features"][:MAX_REFERENCE_IMAGES]:
        if not isinstance(feature, dict) or not isinstance(feature.get("id"), str):
            continue
        if feature["id"] in seen:
            continue
        geometry, assets = feature.get("geometry"), feature.get("assets")
        if not isinstance(geometry, dict) or geometry.get("type") != "Point" or not isinstance(assets, dict):
            continue
        coords = geometry.get("coordinates")
        if not isinstance(coords, list) or len(coords) < 2:
            continue
        try:
            lon, lat = float(coords[0]), float(coords[1])
        except (TypeError, ValueError):
            continue
        if not (math.isfinite(lat) and math.isfinite(lon) and -90 <= lat <= 90 and -180 <= lon <= 180):
            continue
        thumbnail = assets.get("thumb") or assets.get("thumbnail")
        href = thumbnail.get("href") if isinstance(thumbnail, dict) else None
        if not isinstance(href, str):
            continue
        links = feature.get("links") or []
        source_url = next((link.get("href") for link in links if isinstance(link, dict)
                           and link.get("rel") == "self" and isinstance(link.get("href"), str)), None)
        if not source_url:
            continue
        properties = feature.get("properties") or {}
        if not isinstance(properties, dict):
            properties = {}
        seen.add(feature["id"])
        items.append({"item_id": feature["id"], "collection": feature.get("collection"),
                      "latitude": lat, "longitude": lon, "thumbnail_url": href,
                      "source_url": source_url, "license": properties.get("license"),
                      "captured_at": properties.get("datetime"),
                      "sequence_rank": properties.get("geovisio:rank_in_collection")})
    return items, query_url


def _allowed_asset_url(url: str) -> bool:
    try:
        parsed = urlsplit(url)
        invalid_authority = parsed.username or parsed.password or parsed.port not in (None, 443)
    except ValueError:
        return False
    if parsed.scheme != "https" or invalid_authority or not parsed.hostname:
        return False
    host = parsed.hostname.lower().rstrip(".")
    try:
        address = ipaddress.ip_address(host)
        if not address.is_global:
            return False
    except ValueError:
        pass
    hosts = DEFAULT_ASSET_HOSTS | {name.strip().lower() for name in
                                  os.environ.get("OSINT_PINBOARD_PANORAMAX_ASSET_HOSTS", "").split(",") if name.strip()}
    return host in hosts


def download_thumbnail(url: str) -> bytes:
    """Reject untrusted hosts, redirects and oversized or invalid image assets."""
    if not _allowed_asset_url(url):
        raise ProviderError("Reference thumbnail host is not allowlisted")
    try:
        with httpx.Client(timeout=httpx.Timeout(12.0, connect=5.0), follow_redirects=False,
                          headers={"User-Agent": USER_AGENT, "Accept": "image/jpeg,image/webp,image/png"}) as client:
            with client.stream("GET", url) as response:
                if response.is_redirect:
                    raise ProviderError("Reference thumbnail redirect is not allowed")
                response.raise_for_status()
                if (response.headers.get("content-type", "").split(";", 1)[0].lower() not in
                        {"image/jpeg", "image/webp", "image/png"}):
                    raise ProviderError("Reference thumbnail is not a supported image")
                chunks = []
                size = 0
                for chunk in response.iter_bytes():
                    size += len(chunk)
                    if size > MAX_THUMBNAIL_BYTES:
                        raise ProviderError("Reference thumbnail exceeds 2 MB")
                    chunks.append(chunk)
        data = b"".join(chunks)
        with Image.open(io.BytesIO(data)) as image:
            if image.width * image.height > 12_000_000:
                raise ProviderError("Reference thumbnail exceeds 12 megapixels")
            image.verify()
        return data
    except (httpx.HTTPError, OSError, ValueError) as exc:
        raise ProviderError(f"Reference thumbnail unavailable: {type(exc).__name__}") from exc


def rank_with_megaloc(query_path: Path, reference_paths: list[Path]) -> dict:
    if not megaloc_available():
        raise RuntimeError("MegaLoc local code and weights are not configured")
    python = os.environ.get("OSINT_PINBOARD_MEGALOC_PYTHON", sys.executable)
    try:
        result = subprocess.run([python, "-m", "osint_pinboard.megaloc_worker", str(query_path),
                                 *map(str, reference_paths)], capture_output=True, text=True,
                                timeout=300, check=False)
    except (OSError, subprocess.TimeoutExpired) as exc:
        raise RuntimeError(f"MegaLoc worker failed: {type(exc).__name__}") from exc
    if result.returncode != 0:
        raise RuntimeError((result.stderr or result.stdout)[-600:] or "MegaLoc worker failed")
    try:
        data = json.loads(result.stdout.strip().splitlines()[-1])
    except (ValueError, IndexError) as exc:
        raise RuntimeError("MegaLoc returned invalid JSON") from exc
    if "error" in data:
        raise RuntimeError(str(data["error"])[:500])
    scores = data.get("similarities")
    if (not isinstance(scores, list) or len(scores) != len(reference_paths) or
            any(type(score) not in (int, float) or not math.isfinite(score) or not -1 <= score <= 1
                for score in scores)):
        raise RuntimeError("MegaLoc returned invalid similarity scores")
    return data
