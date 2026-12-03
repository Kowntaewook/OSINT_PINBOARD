"""Operator-triggered scan of a bounded public Bluesky author feed.

Matches are source suggestions only. Neither account ownership nor a personal
relationship follows from a mention, repost, reply, or wording match.
"""

from __future__ import annotations

import re
import unicodedata
from datetime import datetime
from urllib.parse import urlencode

from .providers import ProviderError, fetch_json
from .subjects import normalize


POST_URI = re.compile(r"^at://(?P<did>did:[A-Za-z0-9:%._-]+)/app\.bsky\.feed\.post/(?P<rkey>[A-Za-z0-9]+)$")
FRIEND_WORDING = re.compile(r"\b(my|our)\s+(friend|buddy)\b|친구", re.I)
WORK_WORDING = re.compile(r"\b(works? at|working at|staff at|employee at)\b|근무|일하", re.I)


def _match_phrase(text: str, phrase: str) -> bool:
    text = unicodedata.normalize("NFKC", text).casefold()
    phrase = unicodedata.normalize("NFKC", phrase).casefold()
    # Korean particles and honorifics attach directly to names. Word boundaries
    # would hide common mentions such as "김민수씨"; retain boundaries for Latin terms.
    if any("\u3400" <= char <= "\u9fff" or "\uac00" <= char <= "\ud7a3" for char in phrase):
        return phrase in text
    return re.search(r"(?<!\w)" + re.escape(phrase) + r"(?!\w)", text) is not None


def _published_at(value: object) -> str | None:
    if not isinstance(value, str):
        return None
    try:
        instant = datetime.fromisoformat(value.replace("Z", "+00:00"))
        return instant.isoformat() if instant.utcoffset() is not None else None
    except ValueError:
        return None


def scan_bluesky_author(handle: str, query_term: str, limit: int = 50) -> dict:
    """Return source-linked posts containing the exact requested phrase locally."""
    handle = handle.strip().removeprefix("@").lower()
    if "." not in handle:
        handle += ".bsky.social"
    handle, _ = normalize("domain", handle)
    query_term = " ".join(unicodedata.normalize("NFKC", query_term).casefold().split())
    if not 2 <= len(query_term) <= 120 or not any(char.isalnum() for char in query_term):
        raise ValueError("Search phrase must be 2–120 characters and contain a letter or digit")
    if type(limit) is not int or not 1 <= limit <= 50:
        raise ValueError("Scan limit must be 1–50 public posts")
    profile_url = "https://public.api.bsky.app/xrpc/app.bsky.actor.getProfile?" + urlencode({"actor": handle})
    profile = fetch_json(profile_url, empty_statuses=(400, 404))
    if profile is None:
        return {"handle": handle, "fetched": 0, "scanned": 0, "suggestions": []}
    if not isinstance(profile, dict) or not isinstance(profile.get("did"), str):
        raise ProviderError("Unexpected Bluesky profile response")
    account_did = profile["did"]
    url = "https://public.api.bsky.app/xrpc/app.bsky.feed.getAuthorFeed?" + urlencode({
        "actor": account_did, "limit": limit, "filter": "posts_with_replies", "includePins": "false",
    })
    data = fetch_json(url, empty_statuses=(400, 404))
    if data is None:
        return {"handle": handle, "fetched": 0, "scanned": 0, "suggestions": []}
    if not isinstance(data, dict) or not isinstance(data.get("feed"), list):
        raise ProviderError("Unexpected Bluesky author feed response")
    suggestions = []
    scanned = 0
    seen_uris: set[str] = set()
    for item in data["feed"][:limit]:
        if not isinstance(item, dict) or item.get("reason"):
            continue  # Reposts do not make the requested account the source author.
        post = item.get("post")
        if not isinstance(post, dict) or not isinstance(post.get("author"), dict):
            continue
        match = POST_URI.fullmatch(str(post.get("uri") or ""))
        author = post["author"]
        if not match or author.get("did") != account_did or match.group("did") != account_did:
            continue
        if post["uri"] in seen_uris:
            continue
        seen_uris.add(post["uri"])
        record = post.get("record")
        if not isinstance(record, dict) or not isinstance(record.get("text"), str):
            continue
        scanned += 1
        text = record["text"]
        if not _match_phrase(text, query_term):
            continue
        actual_handle = author.get("handle")
        if not isinstance(actual_handle, str):
            continue
        hint = "post contains friend wording" if FRIEND_WORDING.search(text) else (
            "post contains work wording" if WORK_WORDING.search(text) else "mention only")
        suggestions.append({
            "account_handle": actual_handle, "account_did": match.group("did"),
            "post_uri": post["uri"],
            "post_url": f"https://bsky.app/profile/{match.group('did')}/post/{match.group('rkey')}",
            "query_term": query_term, "excerpt": text[:2000],
            "language_hint": hint, "published_at": _published_at(record.get("createdAt")),
        })
    return {"handle": handle, "fetched": min(len(data["feed"]), limit),
            "scanned": scanned, "suggestions": suggestions}
