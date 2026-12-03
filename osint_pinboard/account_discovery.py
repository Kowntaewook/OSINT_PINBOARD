"""Bounded public username checks. A hit establishes a page, not its owner."""

from __future__ import annotations

import asyncio
import importlib.resources
import importlib.util
import logging
import re
import unicodedata
from html.parser import HTMLParser
from typing import Any
from urllib.parse import urlsplit

import httpx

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
PUBLIC_PAGE_SITES = {"Instagram", "Facebook"}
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


class _PageMetadata(HTMLParser):
    def __init__(self) -> None:
        super().__init__()
        self.tags: dict[str, str] = {}

    def handle_starttag(self, tag: str, attrs: list[tuple[str, str | None]]) -> None:
        values = dict(attrs)
        if tag == "meta" and values.get("property") in {"og:url", "og:title"}:
            self.tags[values["property"]] = values.get("content") or ""
        elif tag == "link" and values.get("rel") == "canonical":
            self.tags["canonical"] = values.get("href") or ""


def _public_page_check(handle: str, site: str) -> dict[str, Any]:
    """Check exact public page metadata; generic/login pages never prove absence."""
    if site not in PUBLIC_PAGE_SITES:
        raise ValueError("Public page check supports Instagram and Facebook")
    url = (f"https://www.instagram.com/{handle}/" if site == "Instagram" else
           f"https://www.facebook.com/{handle}")
    result = {"handle": handle, "site": site, "status": "unknown", "profile_url": None,
              "http_status": None, "reason": "Public page did not confirm this username"}
    try:
        with httpx.Client(timeout=8, follow_redirects=False,
                          headers={"User-Agent": "Mozilla/5.0", "Accept-Encoding": "identity"}) as client:
            with client.stream("GET", url) as response:
                result["http_status"] = response.status_code
                if response.status_code in {401, 403, 429}:
                    result.update(status="blocked", reason=f"HTTP {response.status_code} access restriction")
                    return result
                if response.is_redirect:
                    result["reason"] = "Public page redirected; account status unverified"
                    return result
                if response.status_code != 200:
                    result["reason"] = f"HTTP {response.status_code}; absence unverified"
                    return result
                if "text/html" not in response.headers.get("content-type", "").lower():
                    result["reason"] = "Unexpected public page content type"
                    return result
                body = bytearray()
                for chunk in response.iter_bytes():
                    body.extend(chunk)
                    if len(body) > 2_000_000:
                        result["reason"] = "Public page exceeded response limit"
                        return result
    except (httpx.HTTPError, ValueError) as exc:
        result["reason"] = f"Public page request failed: {type(exc).__name__}"
        return result
    metadata = _PageMetadata()
    metadata.feed(body.decode("utf-8", errors="replace"))
    expected = urlsplit(url)
    def exact_account(value: str) -> bool:
        if not _allowed_site_url(value, site):
            return False
        parsed = urlsplit(value)
        return (parsed.path.rstrip("/").casefold() == expected.path.rstrip("/").casefold()
                and not parsed.query and not parsed.fragment)
    if (metadata.tags.get("og:title") and exact_account(metadata.tags.get("og:url", ""))
            and exact_account(metadata.tags.get("canonical", ""))):
        result.update(status="found", profile_url=url,
                      reason="Exact canonical and og:url on public profile page")
    return result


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
    elif raw_status == "AVAILABLE" and site not in PUBLIC_PAGE_SITES and http_status in {200, 404, 410} and not getattr(result, "error", None):
        status = "not_found"
    else:
        status = "unknown"
    return {"handle": handle, "site": site, "status": status,
            "profile_url": profile_url if status == "found" else None,
            "http_status": http_status, "reason": reason or raw_status.lower().replace("_", " ")}


def check_public_accounts(handles: list[str], sites: list[str]) -> list[dict[str, Any]]:
    """Use pinned Maigret rules and strict public-page checks without recursion."""
    handles, sites = selected_handles(handles), selected_sites(sites)
    maigret_sites = [site for site in sites if site not in PUBLIC_PAGE_SITES]
    database = None
    maigret_search = None
    if maigret_sites:
        if not maigret_available():
            raise RuntimeError("Install the accounts extra (maigret==0.6.7) for GitHub, GitLab, or Reddit checks")
        from maigret import search as maigret_search
        from maigret.sites import MaigretDatabase
        path = importlib.resources.files("maigret").joinpath("resources/data.json")
        database = MaigretDatabase().load_from_path(str(path))
    site_dict = {}
    unsupported = set()
    for site in sites:
        if site in PUBLIC_PAGE_SITES:
            continue
        definition = database.sites_dict.get(site) if database else None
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
                                            no_progressbar=True) if site_dict else {}
            except Exception as exc:
                rows = {}
                failure = f"Site checks failed: {type(exc).__name__}"
            else:
                failure = None
            for site in sites:
                if site in PUBLIC_PAGE_SITES:
                    checks.append(await asyncio.to_thread(_public_page_check, handle, site))
                    continue
                item = _check_result(handle, site, rows.get(site))
                if site in unsupported:
                    item.update(status="unknown", profile_url=None, reason="Site rule unavailable or disabled")
                elif failure:
                    item.update(reason=failure)
                checks.append(item)
        return checks

    return asyncio.run(run())
