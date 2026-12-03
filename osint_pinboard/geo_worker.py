"""Optional GeoCLIP process. Install with `pip install '.[geo]'`."""

from __future__ import annotations

import json
import math
import sys
from contextlib import redirect_stdout
from contextlib import contextmanager
from importlib.metadata import version
from pathlib import Path
from tempfile import TemporaryDirectory

from PIL import Image, ImageOps


@contextmanager
def oriented_input(path: str):
    """Give GeoCLIP the same upright pixels shown in the photo preview."""
    with Image.open(path) as image:
        orientation = image.getexif().get(274)
        if orientation in (None, 1):
            yield path
            return
        with TemporaryDirectory(prefix="pinboard-geoclip-") as temporary:
            output = Path(temporary) / "upright.jpg"
            ImageOps.exif_transpose(image).convert("RGB").save(output, format="JPEG", quality=92, exif=b"")
            yield str(output)


def unique_candidates(points, scores, limit: int = 5) -> list[dict[str, float]]:
    candidates: list[dict[str, float]] = []
    seen: set[tuple[float, float]] = set()
    for point, score in zip(points, scores):
        latitude, longitude = float(point[0]), float(point[1])
        raw_score = float(score)
        if not (math.isfinite(latitude) and math.isfinite(longitude) and math.isfinite(raw_score)):
            continue
        if not (-90 <= latitude <= 90 and -180 <= longitude <= 180):
            continue
        key = (round(latitude, 6), round(longitude, 6))
        if key in seen:
            continue
        seen.add(key)
        candidates.append({"latitude": latitude, "longitude": longitude, "score": raw_score})
        if len(candidates) == limit:
            break
    return candidates


def main() -> int:
    try:
        # GeoCLIP and its dependencies may print status messages to stdout.
        # Reserve stdout for the machine-readable result consumed by the API.
        with redirect_stdout(sys.stderr):
            from geoclip import GeoCLIP  # type: ignore[import-not-found]

            model = GeoCLIP()
            with oriented_input(sys.argv[1]) as image_path:
                points, scores = model.predict(image_path, top_k=min(100, len(model.gps_gallery)))
        candidates = unique_candidates(points, scores)
        print(json.dumps({"candidates": candidates, "model_version": version("geoclip")}))
        return 0
    except Exception as exc:  # subprocess boundary: report without a traceback or image path
        print(json.dumps({"error": f"{type(exc).__name__}: {exc}"}))
        return 0


if __name__ == "__main__":
    raise SystemExit(main())
