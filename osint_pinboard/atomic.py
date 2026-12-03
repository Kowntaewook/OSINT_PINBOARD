"""Replace completed local exports without exposing a partial artifact."""

from __future__ import annotations

import os
import tempfile
from pathlib import Path
from typing import Callable


def atomic_file(destination: Path, write_and_verify: Callable[[Path], None]) -> Path:
    destination = Path(destination)
    destination.parent.mkdir(parents=True, exist_ok=True)
    fd, name = tempfile.mkstemp(prefix=f".{destination.name}.", suffix=".tmp", dir=destination.parent)
    temporary = Path(name)
    try:
        os.close(fd)
        write_and_verify(temporary)
        with temporary.open("rb") as handle:
            os.fsync(handle.fileno())
        os.replace(temporary, destination)
        return destination
    finally:
        temporary.unlink(missing_ok=True)


def atomic_text(destination: Path, value: str) -> Path:
    def write(path: Path) -> None:
        path.write_text(value, encoding="utf-8")

    return atomic_file(destination, write)
