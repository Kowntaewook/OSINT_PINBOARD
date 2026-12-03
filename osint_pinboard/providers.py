"""Bounded, public-source lookups. A lookup runs only when the operator requests it."""

from __future__ import annotations

import ipaddress
import importlib.util
import re
import unicodedata
from collections.abc import Callable
from typing import Any
from urllib.parse import parse_qs, quote, urlencode, urlsplit

import httpx

from .types import Finding, LookupResult

USER_AGENT = "OSINT-Pinboard/0.1 (local open-source investigation tool; https://github.com/Kowntaewook/OSINT_PINBOARD)"
MAX_RESPONSE = 2_000_000


class ProviderError(Exception):
    pass


def fetch_json(url: str, max_bytes: int = MAX_RESPONSE, *, accept: str = "application/json",
               empty_statuses: tuple[int, ...] = (404,), request_headers: dict[str, str] | None = None) -> Any:
    try:
        with httpx.Client(timeout=httpx.Timeout(12.0, connect=5.0), follow_redirects=True,
                          headers={"User-Agent": USER_AGENT, "Accept": accept,
                                   **(request_headers or {})}) as client:
            with client.stream("GET", url) as response:
                if response.status_code in empty_statuses:
                    return None
                if response.status_code == 429:
                    raise ProviderError("Source rate limit reached (HTTP 429)")
                response.raise_for_status()
                chunks: list[bytes] = []
                size = 0
                for chunk in response.iter_bytes():
                    size += len(chunk)
                    if size > max_bytes:
                        raise ProviderError("Source response exceeded size limit")
                    chunks.append(chunk)
                import json
                return json.loads(b"".join(chunks))
    except (httpx.HTTPError, ValueError) as exc:
        raise ProviderError(str(exc)) from exc


def _finding(kind: str, value: str, label: str, relation: str, source: str,
             source_url: str | None, claim: str, data: dict[str, Any] | None = None) -> Finding:
    return Finding(kind, value, label, relation, source, source_url, claim, data or {})


def dns(domain: str) -> LookupResult:
    findings: list[Finding] = []
    for record_type in ("A", "AAAA", "MX"):
        url = f"https://cloudflare-dns.com/dns-query?name={quote(domain)}&type={record_type}"
        data = fetch_json(url, accept="application/dns-json")
        if not isinstance(data, dict):
            continue
        for answer in (data.get("Answer") or [])[:40]:
            if not isinstance(answer, dict):
                continue
            raw = str(answer.get("data", "")).strip().rstrip(".")
            if record_type in {"A", "AAAA"}:
                try:
                    address = str(ipaddress.ip_address(raw))
                except ValueError:
                    continue
                findings.append(_finding("ip", address, address, "resolves_to", "Cloudflare DNS", url,
                                         f"{domain} has a {record_type} record pointing to {address}",
                                         {"record_type": record_type, "ttl": answer.get("TTL")}))
            elif record_type == "MX":
                host = raw.split(maxsplit=1)[-1].rstrip(".")
                if "." in host:
                    findings.append(_finding("domain", host, host, "mail_exchanger", "Cloudflare DNS", url,
                                             f"{domain} lists {host} as an MX host",
                                             {"record_type": "MX", "raw": raw, "ttl": answer.get("TTL")}))
    return LookupResult("dns", "ok" if findings else "empty", f"{len(findings)} DNS records", tuple(findings))


def rdap(domain: str) -> LookupResult:
    url = f"https://rdap.org/domain/{quote(domain)}"
    data = fetch_json(url)
    if data is None:
        return LookupResult("rdap", "empty", "No RDAP record")
    if not isinstance(data, dict):
        raise ProviderError("Unexpected RDAP response")
    events = {item.get("eventAction"): item.get("eventDate") for item in data.get("events", []) if isinstance(item, dict)}
    details = {"handle": data.get("handle"), "status": data.get("status", []),
               "created": events.get("registration"), "updated": events.get("last changed"),
               "expires": events.get("expiration"), "nameservers": [item.get("ldhName") for item in data.get("nameservers", []) if isinstance(item, dict)][:30]}
    return LookupResult("rdap", "ok", "RDAP record found", (
        _finding("domain", domain, domain, "registration", "RDAP", url,
                 f"Registration information for {domain}", details),
    ))


def certificate_transparency(domain: str) -> LookupResult:
    url = f"https://crt.sh/?q={quote('%.' + domain)}&output=json"
    data = fetch_json(url)
    if data is None:
        return LookupResult("certificates", "empty", "No certificate records")
    if not isinstance(data, list):
        raise ProviderError("Unexpected certificate response")
    names: set[str] = set()
    for item in data:
        if not isinstance(item, dict):
            continue
        for name in str(item.get("name_value", "")).splitlines():
            name = name.strip().lower().removeprefix("*.")
            if name != domain and name.endswith("." + domain):
                names.add(name)
    selected = sorted(names)[:40]
    findings = tuple(_finding("domain", name, name, "certificate_name", "crt.sh", url,
                              f"A public certificate record contains {name}") for name in selected)
    return LookupResult("certificates", "ok" if findings else "empty",
                        f"{len(names)} unique subdomains; {len(selected)} returned", findings)


def internetdb(ip: str) -> LookupResult:
    address = ipaddress.ip_address(ip)
    if not address.is_global:
        return LookupResult("internetdb", "empty", "Private or non-global IP; external lookup skipped")
    url = f"https://internetdb.shodan.io/{quote(ip)}"
    data = fetch_json(url)
    if data is None:
        return LookupResult("internetdb", "empty", "No InternetDB record")
    if not isinstance(data, dict):
        raise ProviderError("Unexpected InternetDB response")
    details = {"ports": data.get("ports", []), "vulns": data.get("vulns", []),
               "tags": data.get("tags", []), "cpes": data.get("cpes", [])}
    findings: list[Finding] = [_finding("ip", ip, ip, "internetdb", "Shodan InternetDB", url,
                                        f"InternetDB data for {ip}", details)]
    for host in data.get("hostnames", [])[:30]:
        if isinstance(host, str) and "." in host:
            findings.append(_finding("domain", host, host, "hostname", "Shodan InternetDB", url,
                                     f"InternetDB associates {host} with {ip}"))
    return LookupResult("internetdb", "ok", f"{len(findings)} findings", tuple(findings))


def github(username: str) -> LookupResult:
    url = f"https://api.github.com/users/{quote(username)}"
    data = fetch_json(url)
    if data is None:
        return LookupResult("github", "empty", "GitHub account not found")
    if not isinstance(data, dict) or not data.get("login"):
        raise ProviderError("Unexpected GitHub response")
    details = {key: data.get(key) for key in ("name", "bio", "company", "location", "blog",
                                            "public_repos", "followers", "created_at", "avatar_url")}
    profile_url = f"https://github.com/{quote(str(data['login']), safe='')}"
    return LookupResult("github", "ok", "GitHub account found", (
        _finding("profile", profile_url, f"GitHub: {data['login']}", "profile", "GitHub",
                 profile_url, f"Public GitHub account for {username}", details),
    ))


def gitlab(username: str) -> LookupResult:
    url = f"https://gitlab.com/api/v4/users?username={quote(username)}"
    data = fetch_json(url)
    if not isinstance(data, list):
        raise ProviderError("Unexpected GitLab response")
    matches = [item for item in data if isinstance(item, dict) and
               str(item.get("username", "")).lower() == username.lower()]
    if not matches:
        return LookupResult("gitlab", "empty", "GitLab account not found")
    item = matches[0]
    details = {key: item.get(key) for key in ("name", "state", "avatar_url", "public_email", "bio")}
    profile_url = f"https://gitlab.com/{quote(str(item['username']), safe='')}"
    return LookupResult("gitlab", "ok", "GitLab account found", (
        _finding("profile", profile_url, f"GitLab: {item['username']}", "profile", "GitLab",
                 profile_url, f"Public GitLab account for {username}", details),
    ))


def email_domain(email: str) -> LookupResult:
    domain = email.rsplit("@", 1)[1]
    url = f"https://cloudflare-dns.com/dns-query?name={quote(domain)}&type=MX"
    data = fetch_json(url, accept="application/dns-json")
    if not isinstance(data, dict):
        raise ProviderError("Unexpected DNS response")
    records = [str(item.get("data", "")) for item in (data.get("Answer") or [])
               if isinstance(item, dict) and item.get("type") == 15]
    finding = _finding("domain", domain, domain, "email_domain", "Cloudflare DNS", url,
                       f"Domain portion of {email}; {len(records)} MX records",
                       {"mx_records": records[:30]})
    return LookupResult("email_domain", "ok", "Email domain checked", (finding,))


def _name_key(value: str) -> str:
    return " ".join(unicodedata.normalize("NFKC", value).casefold().split())


SOCIAL_IDS = {
    "P2002": ("X", "https://x.com/{}"),
    "P2003": ("Instagram", "https://www.instagram.com/{}/"),
    "P2013": ("Facebook", "https://www.facebook.com/{}"),
    "P7085": ("TikTok", "https://www.tiktok.com/@{}"),
    "P6634": ("LinkedIn", "https://www.linkedin.com/in/{}/"),
}


def _wikidata_social(entity: dict[str, Any], item_id: str, name: str) -> list[Finding]:
    findings: list[Finding] = []
    source_url = f"https://www.wikidata.org/wiki/{item_id}"
    claims = entity.get("claims") or {}
    for property_id, (platform, template) in SOCIAL_IDS.items():
        statements = claims.get(property_id) or []
        if not isinstance(statements, list):
            continue
        for claim in statements[:2]:
            if not isinstance(claim, dict) or claim.get("rank") == "deprecated":
                continue
            value = ((claim.get("mainsnak") or {}).get("datavalue") or {}).get("value")
            if not isinstance(value, str):
                continue
            handle = value.strip().lstrip("@")
            if not re.fullmatch(r"[\w.-]{2,80}", handle, re.UNICODE):
                continue
            profile_url = template.format(quote(handle, safe=".-"))
            findings.append(_finding(
                "profile", profile_url, f"{platform}: {handle}",
                "possible_profile_name_match", "Wikidata", source_url,
                f"Wikidata item {item_id} for {name} lists this {platform} account; identity is unverified",
                {"platform": platform, "handle": handle, "wikidata_id": item_id,
                 "wikidata_property": property_id, "match_basis": "listed_social_identifier",
                 "identity_verified": False},
            ))
    return findings


def wikidata_people(name: str) -> LookupResult:
    language = "ko" if re.search(r"[\uac00-\ud7a3]", name) else "en"
    search_url = "https://www.wikidata.org/w/api.php?" + urlencode({
        "action": "wbsearchentities", "search": name, "language": language,
        "type": "item", "limit": 10, "format": "json",
    })
    search = fetch_json(search_url)
    if not isinstance(search, dict) or not isinstance(search.get("search"), list):
        raise ProviderError("Unexpected Wikidata search response")
    matches = [item for item in search["search"][:10] if isinstance(item, dict)
               and re.fullmatch(r"Q\d+", str(item.get("id", "")))
               and (_name_key(str(item.get("label", ""))) == _name_key(name)
                    or _name_key(str((item.get("match") if isinstance(item.get("match"), dict) else {}).get("text", ""))) == _name_key(name))]
    if not matches:
        return LookupResult("wikidata_people", "empty", "No exact-name Wikidata entries")
    ids = [item["id"] for item in matches[:8]]
    detail_url = "https://www.wikidata.org/w/api.php?" + urlencode({
        "action": "wbgetentities", "ids": "|".join(ids), "props": "claims",
        "format": "json",
    })
    details = fetch_json(detail_url, max_bytes=4_000_000)
    if not isinstance(details, dict) or not isinstance(details.get("entities"), dict):
        raise ProviderError("Unexpected Wikidata entity response")
    findings: list[Finding] = []
    people_count = 0
    social_count = 0
    for item in matches:
        entity = details["entities"].get(item["id"])
        if not isinstance(entity, dict):
            continue
        human = any(isinstance(value, dict) and value.get("id") == "Q5"
                    for claim in (entity.get("claims") or {}).get("P31", []) if isinstance(claim, dict)
                    for value in [((claim.get("mainsnak") or {}).get("datavalue") or {}).get("value")])
        if not human:
            continue
        profile_url = f"https://www.wikidata.org/wiki/{item['id']}"
        findings.append(_finding(
            "profile", profile_url, f"Wikidata: {item.get('label') or name}",
            "possible_profile_name_match", "Wikidata", profile_url,
            f"Wikidata human entry matches the name {name}; identity is unverified",
            {"description": item.get("description"), "match_basis": "exact_name",
             "identity_verified": False, "wikidata_id": item["id"]},
        ))
        people_count += 1
        social = _wikidata_social(entity, item["id"], name)[:max(0, 10 - social_count)]
        findings.extend(social)
        social_count += len(social)
        if people_count == 5:
            break
    return LookupResult("wikidata_people", "ok" if findings else "empty",
                        f"{people_count} public person entries; {social_count} listed social profiles", tuple(findings))


def openalex_people(name: str) -> LookupResult:
    url = "https://api.openalex.org/authors?" + urlencode({
        "search": name, "per_page": 10,
        "select": "id,display_name,display_name_alternatives,works_count,orcid,last_known_institutions",
    })
    data = fetch_json(url)
    if not isinstance(data, dict) or not isinstance(data.get("results"), list):
        raise ProviderError("Unexpected OpenAlex response")
    findings: list[Finding] = []
    for item in data["results"][:10]:
        if not isinstance(item, dict):
            continue
        display = str(item.get("display_name") or "")
        alternatives = item.get("display_name_alternatives") or []
        if not isinstance(alternatives, list):
            alternatives = []
        if (_name_key(display) != _name_key(name)
                and not any(_name_key(str(alt)) == _name_key(name) for alt in alternatives[:20])):
            continue
        author_id = str(item.get("id") or "").rsplit("/", 1)[-1]
        if not re.fullmatch(r"A\d+", author_id):
            continue
        profile_url = f"https://openalex.org/authors/{author_id}"
        institutions = [str(inst.get("display_name")) for inst in (item.get("last_known_institutions") or [])[:3]
                        if isinstance(inst, dict) and inst.get("display_name")]
        findings.append(_finding(
            "profile", profile_url, f"OpenAlex: {display}",
            "possible_profile_name_match", "OpenAlex", profile_url,
            f"OpenAlex author record matches the name {name}; identity is unverified",
            {"institutions": institutions, "works_count": item.get("works_count"),
             "orcid": item.get("orcid"), "match_basis": "exact_name", "identity_verified": False},
        ))
        if len(findings) == 5:
            break
    return LookupResult("openalex_people", "ok" if findings else "empty",
                        f"{len(findings)} public author candidates", tuple(findings))


def github_people(name: str) -> LookupResult:
    query = f'"{name}" in:fullname type:user'
    url = "https://api.github.com/search/users?" + urlencode({"q": query, "per_page": 5})
    data = fetch_json(url)
    if not isinstance(data, dict) or not isinstance(data.get("items"), list):
        raise ProviderError("Unexpected GitHub user search response")
    findings: list[Finding] = []
    for item in data["items"][:5]:
        if not isinstance(item, dict) or not isinstance(item.get("login"), str):
            continue
        login = item["login"]
        account = fetch_json(f"https://api.github.com/users/{quote(login, safe='')}")
        if not isinstance(account, dict) or _name_key(str(account.get("name") or "")) != _name_key(name):
            continue
        profile_url = f"https://github.com/{quote(login, safe='')}"
        findings.append(_finding(
            "profile", profile_url, f"GitHub: {login}",
            "possible_profile_name_match", "GitHub", profile_url,
            f"Public GitHub profile displays the name {name}; identity is unverified",
            {"display_name": account.get("name"), "bio": account.get("bio"),
             "company": account.get("company"), "public_repos": account.get("public_repos"),
             "match_basis": "exact_name", "identity_verified": False},
        ))
        if len(findings) == 5:
            break
    return LookupResult("github_people", "ok" if findings else "empty",
                        f"{len(findings)} public account candidates", tuple(findings))


def bluesky_people(name: str) -> LookupResult:
    url = "https://public.api.bsky.app/xrpc/app.bsky.actor.searchActors?" + urlencode({
        "q": name, "limit": 20,
    })
    data = fetch_json(url)
    if not isinstance(data, dict) or not isinstance(data.get("actors"), list):
        raise ProviderError("Unexpected Bluesky search response")
    findings: list[Finding] = []
    for actor in data["actors"][:20]:
        if not isinstance(actor, dict) or _name_key(str(actor.get("displayName") or "")) != _name_key(name):
            continue
        handle = actor.get("handle")
        if not isinstance(handle, str) or not re.fullmatch(r"[A-Za-z0-9.-]{3,253}", handle):
            continue
        profile_url = f"https://bsky.app/profile/{quote(handle, safe='.-')}"
        findings.append(_finding(
            "profile", profile_url, f"Bluesky: @{handle}",
            "possible_profile_name_match", "Bluesky", profile_url,
            f"Public Bluesky profile displays the name {name}; identity is unverified",
            {"platform": "Bluesky", "handle": handle, "description": actor.get("description"),
             "match_basis": "exact_display_name", "identity_verified": False},
        ))
        if len(findings) == 5:
            break
    return LookupResult("bluesky_people", "ok" if findings else "empty",
                        f"{len(findings)} public social account candidates", tuple(findings))


def bluesky_username(username: str) -> LookupResult:
    handle = username if "." in username else f"{username}.bsky.social"
    url = "https://public.api.bsky.app/xrpc/app.bsky.actor.getProfile?" + urlencode({"actor": handle})
    profile = fetch_json(url, empty_statuses=(400, 404))
    if profile is None:
        return LookupResult("bluesky_username", "empty", "Bluesky account not found")
    if not isinstance(profile, dict) or _name_key(str(profile.get("handle") or "")) != _name_key(handle):
        raise ProviderError("Unexpected Bluesky profile response")
    profile_url = f"https://bsky.app/profile/{quote(handle, safe='.-')}"
    finding = _finding(
        "profile", profile_url, f"Bluesky: @{handle}", "profile", "Bluesky", profile_url,
        f"Public Bluesky account for the exact handle {handle}; account owner is unverified",
        {"platform": "Bluesky", "handle": handle, "display_name": profile.get("displayName"),
         "description": profile.get("description"), "identity_verified": False},
    )
    return LookupResult("bluesky_username", "ok", "Public Bluesky account found", (finding,))


def indexed_social_available() -> bool:
    return importlib.util.find_spec("ddgs") is not None


def _indexed_profile_url(value: str, platform: str) -> tuple[str, str] | None:
    """Accept account URLs only, never a post, search page, or lookalike host."""
    try:
        parsed = urlsplit(value)
        invalid_authority = parsed.username or parsed.password or parsed.port not in (None, 443)
    except ValueError:
        return None
    if parsed.scheme != "https" or invalid_authority:
        return None
    host = (parsed.hostname or "").lower()
    parts = [part for part in parsed.path.split("/") if part]
    if platform == "X" and host in {"x.com", "www.x.com", "twitter.com", "www.twitter.com"}:
        if len(parts) == 1 and re.fullmatch(r"[A-Za-z0-9_]{1,15}", parts[0]) and parts[0].lower() not in {"i", "home", "search", "intent", "hashtag", "explore", "settings"}:
            return f"https://x.com/{parts[0]}", parts[0]
    if platform == "Instagram" and host in {"instagram.com", "www.instagram.com"}:
        if len(parts) == 1 and re.fullmatch(r"[A-Za-z0-9._]{1,30}", parts[0]) and parts[0].lower() not in {"p", "reel", "stories", "explore", "accounts", "direct", "about"}:
            return f"https://www.instagram.com/{parts[0]}/", parts[0]
    if platform == "Facebook" and host in {"facebook.com", "www.facebook.com", "m.facebook.com"}:
        if parsed.path == "/profile.php":
            ids = parse_qs(parsed.query).get("id", [])
            if len(ids) == 1 and re.fullmatch(r"\d{5,25}", ids[0]):
                return f"https://www.facebook.com/profile.php?id={ids[0]}", ids[0]
        if len(parts) == 3 and parts[0].lower() == "people" and re.fullmatch(r"[A-Za-z0-9._%-]{2,100}", parts[1]) and re.fullmatch(r"\d{5,25}", parts[2]):
            return f"https://www.facebook.com/people/{parts[1]}/{parts[2]}/", parts[2]
        if len(parts) == 1 and re.fullmatch(r"[A-Za-z0-9.]{5,50}", parts[0]) and parts[0].lower() not in {"search", "groups", "watch", "reel", "events", "marketplace", "profile.php", "pages", "photo.php"}:
            return f"https://www.facebook.com/{parts[0]}", parts[0]
    return None


def indexed_social_people(name: str, platform: str) -> LookupResult:
    """Search public web index for profile leads; no platform API or login."""
    if platform not in {"X", "Instagram", "Facebook"}:
        raise ValueError("Unsupported platform")
    if not indexed_social_available():
        raise ProviderError("Install ddgs for indexed profile search")
    from ddgs import DDGS

    site = {"X": "x.com", "Instagram": "instagram.com", "Facebook": "facebook.com"}[platform]
    query = f'site:{site} "{name}"'
    results = None
    failures = []
    region = "kr-kr" if re.search(r"[가-힣]", name) else "wt-wt"
    attempts = [("yahoo", region)]
    if region != "wt-wt":
        attempts.append(("yahoo", "wt-wt"))
    attempts.append(("auto", region))
    for backend, search_region in attempts:
        try:
            results = DDGS(timeout=8).text(query, region=search_region, max_results=10,
                                           backend=backend)
            break
        except Exception as exc:
            failures.append(f"{backend}/{search_region}: {type(exc).__name__}")
    if results is None:
        raise ProviderError("Web index search failed: " + ", ".join(failures))
    if not isinstance(results, list):
        raise ProviderError("Unexpected web index response")
    findings: list[Finding] = []
    seen: set[str] = set()
    escaped = re.escape(_name_key(name)).replace(r"\ ", r"\s+")
    name_pattern = re.compile(rf"(?<!\w){escaped}(?!\w)", re.IGNORECASE)
    for result in results[:10]:
        if not isinstance(result, dict):
            continue
        title, value = result.get("title"), result.get("href")
        if not isinstance(title, str) or not isinstance(value, str) or not name_pattern.search(_name_key(title)):
            continue
        profile = _indexed_profile_url(value, platform)
        if profile is None or profile[0] in seen:
            continue
        seen.add(profile[0])
        profile_url, handle = profile
        findings.append(_finding(
            "profile", profile_url, f"{platform}: @{handle}", "possible_profile_name_match",
            "Web index (DDGS)", profile_url,
            f"Indexed {platform} profile page title contains {name}; account owner is unverified",
            {"platform": platform, "handle": handle, "indexed_title": title[:250],
             "indexed_excerpt": str(result.get("body") or "")[:500],
             "match_basis": "indexed_title_name", "identity_verified": False},
        ))
        if len(findings) == 5:
            break
    provider = f"{platform.lower()}_web_people"
    return LookupResult(provider, "ok" if findings else "empty",
                        f"{len(findings)} indexed {platform} profile leads", tuple(findings))


PROVIDERS: dict[str, tuple[set[str], Callable[[str], LookupResult]]] = {
    "dns": ({"domain"}, dns),
    "rdap": ({"domain"}, rdap),
    "certificates": ({"domain"}, certificate_transparency),
    "internetdb": ({"ip"}, internetdb),
    "github": ({"username"}, github),
    "gitlab": ({"username"}, gitlab),
    "email_domain": ({"email"}, email_domain),
    "wikidata_people": ({"person"}, wikidata_people),
    "openalex_people": ({"person"}, openalex_people),
    "github_people": ({"person"}, github_people),
    "bluesky_people": ({"person"}, bluesky_people),
    "x_web_people": ({"person"}, lambda name: indexed_social_people(name, "X")),
    "instagram_web_people": ({"person"}, lambda name: indexed_social_people(name, "Instagram")),
    "facebook_web_people": ({"person"}, lambda name: indexed_social_people(name, "Facebook")),
    "bluesky_username": ({"username"}, bluesky_username),
}
