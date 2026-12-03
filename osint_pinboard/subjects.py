from __future__ import annotations

import ipaddress
import re
import unicodedata
from urllib.parse import urlsplit

KINDS = {"domain", "ip", "email", "username", "person", "profile", "photo", "video", "place", "text", "other"}
USERNAME = re.compile(r"^[A-Za-z0-9][A-Za-z0-9_.-]{0,252}$")
EMAIL = re.compile(r"^[^\s@]+@[^\s@]+$")


def normalize(kind: str, value: str) -> tuple[str, str]:
    kind = kind.strip().lower()
    value = value.strip()
    if kind not in KINDS:
        raise ValueError(f"Unsupported entity type: {kind}")
    if not value or len(value) > 2048:
        raise ValueError("Value must be 1–2048 characters")
    if kind == "ip":
        return str(ipaddress.ip_address(value)), str(ipaddress.ip_address(value))
    if kind == "domain":
        host = value.rstrip(".").encode("idna").decode("ascii").lower()
        labels = host.split(".")
        if (len(host) > 253 or len(labels) < 2 or
            any(not re.fullmatch(r"[a-z0-9](?:[a-z0-9-]{0,61}[a-z0-9])?", part) for part in labels)):
            raise ValueError("Invalid domain")
        return host, host
    if kind == "email":
        if not EMAIL.fullmatch(value):
            raise ValueError("Invalid email address")
        local, domain = value.rsplit("@", 1)
        normalized_domain, _ = normalize("domain", domain)
        canonical = f"{local}@{normalized_domain}"
        return canonical, canonical
    if kind == "username":
        if not USERNAME.fullmatch(value):
            raise ValueError("Username must be at most 253 letters, digits, dots, dashes or underscores")
        return value, value.lower()
    if kind == "person":
        name = unicodedata.normalize("NFKC", " ".join(value.split()))
        if (len(name) < 2 or len(name) > 120 or not any(char.isalpha() for char in name)
                or any(not (char.isalpha() or char.isspace() or char in "-'’.―") for char in name)):
            raise ValueError("Person name must be 2–120 letters with spaces or name punctuation")
        return name, name.casefold()
    if kind == "profile":
        parsed = urlsplit(value)
        if parsed.scheme not in {"http", "https"} or not parsed.hostname:
            raise ValueError("Profile must be an HTTP(S) URL")
        return value, value.rstrip("/")
    return value, value.lower() if kind == "photo" else value


def detect(value: str) -> str:
    value = value.strip()
    if EMAIL.fullmatch(value):
        return "email"
    try:
        ipaddress.ip_address(value)
        return "ip"
    except ValueError:
        pass
    if "." in value and not any(char.isspace() for char in value):
        try:
            normalize("domain", value)
            return "domain"
        except ValueError:
            pass
    if USERNAME.fullmatch(value):
        return "username"
    raise ValueError("Could not detect type; specify domain, ip, email or username")
