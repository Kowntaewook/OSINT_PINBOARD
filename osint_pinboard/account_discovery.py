"""Bounded public username checks. A hit establishes a page, not its owner."""

from __future__ import annotations

import asyncio
import importlib.resources
import importlib.util
import logging
import re
import unicodedata
from typing import Any
from urllib.parse import urlsplit

from .subjects import normalize

SITES = {
    "GitHub": {"github.com", "api.github.com"},
    "GitLab": {"gitlab.com"},
    "Reddit": {"www.reddit.com", "reddit.com"},
    "Instagram": {"www.instagram.com", "instagram.com"},
    "Facebook": {"www.facebook.com", "facebook.com"},
}
MAX_HANDLES = 6
MAX_SITES = 5
BLOCK_MARKERS = re.compile(r"captcha|cloudflare|rate.?limit|too many requests|forbidden|login required|sign.?in required|access denied", re.I)


def maigret_available() -> bool:
    return importlib.util.find_spec("maigret") is not None


def handle_variants(value: str) -> list[str]:
    """Suggest a few ASCII handles locally; never send a name on preview."""
    name, _ = normalize("person", value)
    ascii_name = unicodedata.normalize("NFKD", name).encode("ascii", "ignore").decode("ascii")
    words = re.findall(r"[a-z0-9]+", ascii_name.lower())
    if not words:
        return []
    if len(words) == 1:
        return words[:1] if len(words[0]) <= 30 else []
    first, last = words[0], words[-1]
    possible = ["".join(words), ".".join(words), "_".join(words),
                f"{first[0]}{last}", f"{first}{last[0]}", f"{last}{first}"]
    return list(dict.fromkeys(item for item in possible if len(item) <= 30))[:MAX_HANDLES]


def selected_handles(values: list[str]) -> list[str]:
    if not 1 <= len(values) <= MAX_HANDLES:
        raise ValueError("Select one to six usernames")
    handles = []
    seen = set()
    for value in values:
        handle, _ = normalize("username", value)
        if len(handle) > 30:
            raise ValueError("Account-check usernames must be at most 30 characters")
        if handle.casefold() not in seen:
            handles.append(handle)
            seen.add(handle.casefold())
    return handles


def selected_sites(values: list[str]) -> list[str]:
    if not 1 <= len(values) <= MAX_SITES or len(set(values)) != len(values) or any(value not in SITES for value in values):
        raise ValueError("Select one to five distinct supported sites")
    return values


def _allowed_site_url(url: str, site: str) -> bool:
    try:
        parsed = urlsplit(url)
        return parsed.scheme == "https" and parsed.hostname in SITES[site] and parsed.port in (None, 443) and not parsed.username and not parsed.password
    except (ValueError, KeyError):
        return False


def _check_result(handle: str, site: str, row: dict[str, Any] | None) -> dict[str, Any]:
    if not isinstance(row, dict):
        return {"handle": handle, "site": site, "status": "unknown", "profile_url": None,
                "http_status": None, "reason": "No site result"}
    result = row.get("status")
    raw_status = getattr(getattr(result, "status", None), "name", "UNKNOWN")
    http_status = row.get("http_status")
    http_status = http_status if isinstance(http_status, int) else None
    reason = str(getattr(result, "error", None) or getattr(result, "context", None) or "")[:300]
    profile_url = row.get("url_user")
    if row.get("is_similar"):
        raw_status = "UNKNOWN"
        reason = "Similar username result is not an exact account check"
    if http_status in {401, 403, 429} or BLOCK_MARKERS.search(reason):
        status = "blocked"
    elif http_status is not None and (http_status < 200 or http_status >= 500 or http_status in {400, 402, 404, 410} and raw_status == "CLAIMED"):
        status = "unknown"
    elif raw_status == "CLAIMED" and isinstance(profile_url, str) and _allowed_site_url(profile_url, site):
        status = "found"
    elif raw_status == "AVAILABLE" and http_status in {200, 404, 410} and not getattr(result, "error", None):
        status = "not_found"
    else:
        status = "unknown"
    return {"handle": handle, "site": site, "status": status,
            "profile_url": profile_url if status == "found" else None,
            "http_status": http_status, "reason": reason or raw_status.lower().replace("_", " ")}


def check_public_accounts(handles: list[str], sites: list[str]) -> list[dict[str, Any]]:
    """Use Maigret's bundled site rules without recursion, updates, or mirrors."""
    handles, sites = selected_handles(handles), selected_sites(sites)
    if not maigret_available():
        raise RuntimeError("Install the accounts extra (maigret==0.6.7) to check public usernames")
    from maigret import search as maigret_search
    from maigret.sites import MaigretDatabase

    path = importlib.resources.files("maigret").joinpath("resources/data.json")
    database = MaigretDatabase().load_from_path(str(path))
    site_dict = {}
    unsupported = set()
    for site in sites:
        definition = database.sites_dict.get(site)
        templates = (definition.url, definition.url_probe or definition.url) if definition else ()
        if not definition or definition.disabled or any(
                not _allowed_site_url(template.replace("{username}", "sampleuser"), site)
                for template in templates):
            unsupported.add(site)
        else:
            site_dict[site] = definition

    logger = logging.getLogger("osint_pinboard.maigret")

    async def run() -> list[dict[str, Any]]:
        checks = []
        for handle in handles:
            try:
                rows = await maigret_search(username=handle, site_dict=site_dict,
                                            logger=logger, timeout=8, max_connections=3,
                                            is_parsing_enabled=False, retries=0,
                                            no_progressbar=True)
            except Exception as exc:
                rows = {}
                failure = f"Site checks failed: {type(exc).__name__}"
            else:
                failure = None
            for site in sites:
                item = _check_result(handle, site, rows.get(site))
                if site in unsupported:
                    item.update(status="unknown", profile_url=None, reason="Site rule unavailable or disabled")
                elif failure:
                    item.update(reason=failure)
                checks.append(item)
        return checks

    return asyncio.run(run())
