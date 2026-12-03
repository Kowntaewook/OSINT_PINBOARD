"""Bounded, public-source lookups. A lookup runs only when the operator requests it."""

from __future__ import annotations

import ipaddress
from collections.abc import Callable
from typing import Any
from urllib.parse import quote

import httpx

from .types import Finding, LookupResult

USER_AGENT = "OSINT-Pinboard/0.1 (local open-source investigation tool; https://github.com/Kowntaewook/OSINT_PINBOARD)"
MAX_RESPONSE = 2_000_000


class ProviderError(Exception):
    pass


def fetch_json(url: str, max_bytes: int = MAX_RESPONSE, *, accept: str = "application/json") -> Any:
    try:
        with httpx.Client(timeout=httpx.Timeout(12.0, connect=5.0), follow_redirects=True,
                          headers={"User-Agent": USER_AGENT, "Accept": accept}) as client:
            with client.stream("GET", url) as response:
                if response.status_code == 404:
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


PROVIDERS: dict[str, tuple[set[str], Callable[[str], LookupResult]]] = {
    "dns": ({"domain"}, dns),
    "rdap": ({"domain"}, rdap),
    "certificates": ({"domain"}, certificate_transparency),
    "internetdb": ({"ip"}, internetdb),
    "github": ({"username"}, github),
    "gitlab": ({"username"}, gitlab),
    "email_domain": ({"email"}, email_domain),
}
