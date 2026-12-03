from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any


@dataclass(frozen=True)
class Finding:
    type: str
    value: str
    label: str
    relation: str
    source: str
    source_url: str | None
    claim: str
    data: dict[str, Any] = field(default_factory=dict)


@dataclass(frozen=True)
class LookupResult:
    provider: str
    status: str  # ok, empty, error
    message: str
    findings: tuple[Finding, ...] = ()
