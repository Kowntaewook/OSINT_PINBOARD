"""Isolated optional PLONK inference; run only with explicit research configuration."""

from __future__ import annotations

import json
import sys
from contextlib import redirect_stdout
from pathlib import Path

from .plonk_model import predict_pinned


def main() -> int:
    try:
        with redirect_stdout(sys.stderr):
            result = predict_pinned(Path(sys.argv[1]), int(sys.argv[2]))
        print(json.dumps(result, allow_nan=False))
    except Exception as exc:
        print(json.dumps({"error": f"{type(exc).__name__}: {exc}"}))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
