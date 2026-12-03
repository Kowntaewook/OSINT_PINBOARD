"""Pin a fresh, country-balanced street cohort for application-seed evaluation."""

from __future__ import annotations

import argparse
import csv
import hashlib
import io
import json
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

from osint_pinboard.clues import distance_km
from scripts.prepare_street_benchmark import METADATA_SHA256, REVISION, DATASET, digest, pin_one


SALT = "osint-pinboard-street-final-v3-app-seed:"


def select(metadata: Path, old_manifest: Path, v2_manifest: Path) -> list[dict]:
    raw = metadata.read_bytes()
    if digest(raw) != METADATA_SHA256:
        raise ValueError("Metadata checksum differs from preregistered source")
    prior = (json.loads(old_manifest.read_text(encoding="utf-8")) +
             json.loads(v2_manifest.read_text(encoding="utf-8")))
    if len(prior) != 180 or len({item["osv5m_id"] for item in prior}) != 180:
        raise ValueError("Expected 180 distinct previous evaluation images")
    excluded = {item["osv5m_id"] for item in prior}
    prior_positions = [(item["latitude"], item["longitude"]) for item in prior]
    groups: dict[str, list[dict]] = {}
    for row in csv.DictReader(io.StringIO(raw.decode("utf-8-sig"))):
        if row["osv5m_id"] not in excluded:
            groups.setdefault(row["country"], []).append(row)
    chosen: list[dict] = []
    countries = sorted(groups, key=lambda country: (-len(groups[country]), country))
    for country in countries:
        rows = sorted(groups[country], key=lambda row: digest((SALT + row["osv5m_id"]).encode()))
        picks = []
        for row in rows:
            point = float(row["lat"]), float(row["lon"])
            if not (-90 <= point[0] <= 90 and -180 <= point[1] <= 180):
                continue
            if any(distance_km(point, previous) < 0.5 for previous in prior_positions):
                continue
            if any(distance_km(point, (item["latitude"], item["longitude"])) < 0.5
                   for item in chosen + picks):
                continue
            picks.append({
                "id": row["filename"].removesuffix(".jpg"), "filename": row["filename"],
                "osv5m_id": row["osv5m_id"], "latitude": point[0], "longitude": point[1],
                "country": country, "scene": "street", "environment": "street", "split": "final_v3",
                "source": f"https://huggingface.co/datasets/{DATASET}/blob/{REVISION}/images/{row['filename']}",
                "license": "CC BY-SA 4.0",
            })
            if len(picks) == 3:
                break
        if len(picks) == 3:
            chosen.extend(picks)
        if len(chosen) == 60:
            break
    if len(chosen) != 60 or len({item["country"] for item in chosen}) != 20:
        raise ValueError("Could not form a 20-country final_v3 cohort")
    return chosen


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("action", choices=("select", "pin"))
    parser.add_argument("--metadata", type=Path, default=Path("/tmp/osint-eu1k/metadata.csv"))
    parser.add_argument("--old-manifest", type=Path, default=Path("docs/street-evaluation-manifest.json"))
    parser.add_argument("--v2-manifest", type=Path, default=Path("docs/street-final-v2-manifest.json"))
    parser.add_argument("--plan", type=Path, default=Path("docs/street-final-v3-plan.json"))
    parser.add_argument("--manifest", type=Path, default=Path("docs/street-final-v3-manifest.json"))
    parser.add_argument("--image-dir", type=Path, default=Path("/tmp/osint-street-evaluation"))
    args = parser.parse_args()
    selected = select(args.metadata, args.old_manifest, args.v2_manifest)
    if args.action == "select":
        args.plan.write_text(json.dumps(selected, indent=2) + "\n", encoding="utf-8")
        print(f"Selected {len(selected)} final_v3 images")
        return
    if json.loads(args.plan.read_text(encoding="utf-8")) != selected:
        raise ValueError("Selection differs from locked plan")
    args.image_dir.mkdir(parents=True, exist_ok=True)
    with ThreadPoolExecutor(max_workers=8) as pool:
        pinned = list(pool.map(lambda row: pin_one(row, args.image_dir), selected))
    args.manifest.write_text(json.dumps(pinned, indent=2) + "\n", encoding="utf-8")
    print(f"Pinned {len(pinned)} final_v3 images")


if __name__ == "__main__":
    main()
