"""Select and pin an EXIF-free, reproducible OSM-Europe-1k evaluation cohort."""

from __future__ import annotations

import argparse
import csv
import hashlib
import io
import json
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

from PIL import Image, ImageOps

from osint_pinboard.clues import distance_km


REVISION = "88eea88e54483bb8573692ca9bf0ed1218762586"
METADATA_SHA256 = "cebb8a4a7f18038664d16e21ed512a6deaf980796aab302a0c250fe309eb4184"
DATASET = "lebfla11/osm-europe-1k"
SALT = "osint-pinboard-street-v1:"
FINAL_V2_SALT = "osint-pinboard-street-final-v2:"


def digest(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def select(metadata: Path) -> list[dict]:
    raw = metadata.read_bytes()
    if digest(raw) != METADATA_SHA256:
        raise ValueError("Metadata checksum differs from preregistered source")
    rows = list(csv.DictReader(io.StringIO(raw.decode("utf-8-sig"))))
    if len(rows) != 1000 or len({row["osv5m_id"] for row in rows}) != 1000:
        raise ValueError("Expected 1,000 distinct source rows")
    rows.sort(key=lambda row: digest((SALT + row["osv5m_id"]).encode()))
    chosen: list[dict] = []
    for row in rows:
        latitude, longitude = float(row["lat"]), float(row["lon"])
        if not (-90 <= latitude <= 90 and -180 <= longitude <= 180):
            continue
        if any(distance_km((latitude, longitude), (item["latitude"], item["longitude"])) < 0.5
               for item in chosen):
            continue
        chosen.append({
            "id": row["filename"].removesuffix(".jpg"),
            "filename": row["filename"],
            "osv5m_id": row["osv5m_id"],
            "latitude": latitude,
            "longitude": longitude,
            "country": row["country"],
            "scene": "street",
            "environment": "street",
            "split": "development" if len(chosen) % 2 == 0 else "final",
            "source": f"https://huggingface.co/datasets/{DATASET}/blob/{REVISION}/images/{row['filename']}",
            "license": "CC BY-SA 4.0",
        })
        if len(chosen) == 120:
            break
    if len(chosen) != 120:
        raise ValueError("Not enough geographically distinct rows")
    return chosen


def select_final_v2(metadata: Path, existing_manifest: Path) -> list[dict]:
    """New balanced holdout from source rows excluded from the earlier 120."""
    raw = metadata.read_bytes()
    if digest(raw) != METADATA_SHA256:
        raise ValueError("Metadata checksum differs from preregistered source")
    prior = json.loads(existing_manifest.read_text(encoding="utf-8"))
    if len(prior) != 120 or len({item["osv5m_id"] for item in prior}) != 120:
        raise ValueError("Expected the prior 120-image benchmark manifest")
    prior_ids = {item["osv5m_id"] for item in prior}
    groups: dict[str, list[dict]] = {}
    for row in csv.DictReader(io.StringIO(raw.decode("utf-8-sig"))):
        if row["osv5m_id"] not in prior_ids:
            groups.setdefault(row["country"], []).append(row)
    countries = sorted(groups, key=lambda country: (-len(groups[country]), country))
    chosen: list[dict] = []
    previous_coordinates = [(item["latitude"], item["longitude"]) for item in prior]
    for country in countries:
        country_rows = sorted(groups[country], key=lambda row: digest(
            (FINAL_V2_SALT + row["osv5m_id"]).encode()))
        picks = []
        for row in country_rows:
            latitude, longitude = float(row["lat"]), float(row["lon"])
            if not (-90 <= latitude <= 90 and -180 <= longitude <= 180):
                continue
            if any(distance_km((latitude, longitude), point) < 0.5
                   for point in previous_coordinates + [(item["latitude"], item["longitude"])
                                                      for item in chosen + picks]):
                continue
            picks.append({
                "id": row["filename"].removesuffix(".jpg"), "filename": row["filename"],
                "osv5m_id": row["osv5m_id"], "latitude": latitude, "longitude": longitude,
                "country": country, "scene": "street", "environment": "street",
                "split": "final_v2",
                "source": f"https://huggingface.co/datasets/{DATASET}/blob/{REVISION}/images/{row['filename']}",
                "license": "CC BY-SA 4.0",
            })
            if len(picks) == 3:
                break
        if len(picks) == 3:
            chosen.extend(picks)
            previous_coordinates.extend((item["latitude"], item["longitude"]) for item in picks)
        if len(chosen) == 60:
            break
    if len(chosen) != 60 or len({item["country"] for item in chosen}) != 20:
        raise ValueError("Could not form a 20-country balanced final cohort")
    return chosen


def pin_one(row: dict, image_dir: Path) -> dict:
    from huggingface_hub import hf_hub_download

    source_path = Path(hf_hub_download(DATASET, f"images/{row['filename']}",
                                      repo_type="dataset", revision=REVISION))
    source = source_path.read_bytes()
    with Image.open(io.BytesIO(source)) as original:
        image = ImageOps.exif_transpose(original).convert("RGB")
        width, height = image.size
        output = image_dir / row["filename"]
        image.save(output, format="JPEG", quality=92, exif=b"")
    data = output.read_bytes()
    with Image.open(io.BytesIO(data)) as check:
        if check.getexif():
            raise ValueError(f"EXIF remains in {row['filename']}")
    return {**row, "source_sha256": digest(source), "input_sha256": digest(data),
            "input_width": width, "input_height": height}


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("action", choices=("select", "pin", "select-final-v2", "pin-final-v2"))
    parser.add_argument("--metadata", type=Path, default=Path("/tmp/osint-eu1k/metadata.csv"))
    parser.add_argument("--plan", type=Path)
    parser.add_argument("--manifest", type=Path)
    parser.add_argument("--existing-manifest", type=Path,
                        default=Path("docs/street-evaluation-manifest.json"))
    parser.add_argument("--image-dir", type=Path, default=Path("/tmp/osint-street-evaluation"))
    args = parser.parse_args()
    final_v2 = args.action.endswith("final-v2")
    args.plan = args.plan or Path("docs/street-final-v2-plan.json" if final_v2 else "docs/street-evaluation-plan.json")
    args.manifest = args.manifest or Path("docs/street-final-v2-manifest.json" if final_v2 else "docs/street-evaluation-manifest.json")
    selected = select_final_v2(args.metadata, args.existing_manifest) if final_v2 else select(args.metadata)
    if args.action.startswith("select"):
        rows = selected
        args.plan.write_text(json.dumps(rows, indent=2) + "\n", encoding="utf-8")
        print(f"Selected {len(rows)} images")
    else:
        rows = json.loads(args.plan.read_text(encoding="utf-8"))
        if rows != selected:
            raise ValueError("Selection plan differs from preregistered procedure")
        args.image_dir.mkdir(parents=True, exist_ok=True)
        with ThreadPoolExecutor(max_workers=8) as pool:
            pinned = list(pool.map(lambda row: pin_one(row, args.image_dir), rows))
        args.manifest.write_text(json.dumps(pinned, indent=2) + "\n", encoding="utf-8")
        print(f"Pinned {len(pinned)} EXIF-free images")


if __name__ == "__main__":
    main()
