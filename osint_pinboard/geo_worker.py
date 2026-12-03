"""Optional GeoCLIP process. Install with `pip install '.[geo]'`."""

from __future__ import annotations

import json
import math
import sys


def main() -> int:
    try:
        from geoclip import GeoCLIP  # type: ignore[import-not-found]

        model = GeoCLIP()
        points, scores = model.predict(sys.argv[1], top_k=5)
        candidates = []
        for point, score in zip(points, scores):
            latitude, longitude = float(point[0]), float(point[1])
            raw_score = float(score)
            if not (math.isfinite(latitude) and math.isfinite(longitude) and math.isfinite(raw_score)):
                continue
            if -90 <= latitude <= 90 and -180 <= longitude <= 180:
                candidates.append({"latitude": latitude, "longitude": longitude, "score": raw_score})
        print(json.dumps({"candidates": candidates}))
        return 0
    except Exception as exc:  # subprocess boundary: report without a traceback or image path
        print(json.dumps({"error": f"{type(exc).__name__}: {exc}"}))
        return 0


if __name__ == "__main__":
    raise SystemExit(main())
