"""Reproduce the small, camera-location-based GeoCLIP evaluation.

Images stay in a local directory. The committed manifest records Commons pages,
camera coordinates and checksums, while this script records per-image errors.
"""

from __future__ import annotations

import argparse
import hashlib
import io
import json
import math
import platform
import statistics
import time
import urllib.error
import urllib.request
from importlib.metadata import version
from pathlib import Path

from PIL import Image, ImageOps

from osint_pinboard.clues import distance_km
from osint_pinboard.geo_worker import unique_candidates


def prepare_image(sample: dict, image_dir: Path, download: bool) -> Path:
    image_dir.mkdir(parents=True, exist_ok=True)
    path = image_dir / f"{sample['id']}.jpg"
    if download:
        request = urllib.request.Request(
            sample["thumbnail_url"],
            headers={"User-Agent": "OSINTPinboardEvaluation/0.1 (local research)"},
        )
        for attempt in range(4):
            try:
                with urllib.request.urlopen(request, timeout=45) as response:
                    source = response.read()
                break
            except urllib.error.HTTPError as exc:
                if exc.code not in {429, 503} or attempt == 3:
                    raise
                time.sleep(5 * (attempt + 1))
        actual = hashlib.sha256(source).hexdigest()
        if actual != sample["source_sha256"]:
            raise ValueError(f"{sample['id']}: Commons thumbnail checksum changed")
        with Image.open(io.BytesIO(source)) as source_image:
            image = ImageOps.exif_transpose(source_image).convert("RGB")
            image.save(path, format="JPEG", quality=92, exif=b"")
        time.sleep(0.5)
    if not path.is_file():
        raise FileNotFoundError(f"{path} is missing; use --download first")
    actual = hashlib.sha256(path.read_bytes()).hexdigest()
    if actual != sample["input_sha256"]:
        raise ValueError(f"{sample['id']}: model input checksum differs from manifest")
    with Image.open(path) as image:
        if image.getexif():
            raise ValueError(f"{sample['id']}: model input contains EXIF")
    return path


def summarize(rows: list[dict], include_groups: bool = True) -> dict:
    valid = [row for row in rows if row["status"] == "ok"]
    summary = {"total": len(rows), "ok": len(valid),
               "empty": sum(row["status"] == "empty" for row in rows),
               "error": sum(row["status"] == "error" for row in rows)}
    for rank in ("top1", "top5"):
        distances = [row[f"{rank}_km"] for row in valid]
        summary[f"{rank}_median_km"] = round(statistics.median(distances), 3) if distances else None
        summary[f"{rank}_p90_nearest_rank_km"] = round(sorted(distances)[math.ceil(0.9 * len(distances)) - 1], 3) if distances else None
        summary[f"{rank}_over_1000_km"] = sum(distance > 1000 for distance in distances)
        summary[f"{rank}_over_1000_km_rate_all"] = round(
            summary[f"{rank}_over_1000_km"] / len(rows), 4) if rows else None
        summary[f"{rank}_hits"] = {
            f"{threshold}_km": sum(distance <= threshold for distance in distances)
            for threshold in (1, 25, 200)
        }
        summary[f"{rank}_hit_rate_all"] = {
            key: round(hits / len(rows), 4) if rows else None
            for key, hits in summary[f"{rank}_hits"].items()
        }
    summary["return_rate_all"] = round(len(valid) / len(rows), 4) if rows else None
    if include_groups:
        summary["by_environment"] = {environment: summarize(
            [row for row in rows if row.get("environment") == environment], False)
            for environment in sorted({row["environment"] for row in rows if row.get("environment")})}
        summary["by_country"] = {country: summarize(
            [row for row in rows if row.get("country") == country], False)
            for country in sorted({row["country"] for row in rows if row.get("country")})}
    return summary


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--manifest", type=Path, default=Path("docs/geoclip-evaluation-manifest.json"))
    parser.add_argument("--image-dir", type=Path, default=Path("/tmp/osint-geoclip-benchmark"))
    parser.add_argument("--output", type=Path, default=Path("/tmp/osint-geoclip-benchmark/results.json"))
    parser.add_argument("--download", action="store_true", help="Download the pinned Commons thumbnails")
    parser.add_argument("--split", choices=("development", "final", "final_v2", "final_v3"),
                        help="Evaluate only the preregistered split")
    parser.add_argument("--gallery", choices=("default", "europe-025"), default="default",
                        help="GeoCLIP GPS gallery; Europe grid is a human-supplied regional prior")
    args = parser.parse_args()
    manifest_sha256 = hashlib.sha256(args.manifest.read_bytes()).hexdigest()
    samples = json.loads(args.manifest.read_text(encoding="utf-8"))
    if args.split:
        samples = [sample for sample in samples if sample.get("split") == args.split]
        if len(samples) != 60:
            raise ValueError(f"Expected 60 pinned {args.split} samples, got {len(samples)}")
    args.image_dir.mkdir(parents=True, exist_ok=True)

    # The production worker uses the same GeoCLIP.predict call and this same
    # candidate filter. Reusing the model avoids ten expensive process starts.
    from geoclip import GeoCLIP

    model = GeoCLIP()
    if args.gallery == "europe-025":
        import torch
        grid = [[34 + lat_index * 0.25, -25 + lon_index * 0.25]
                for lat_index in range(153) for lon_index in range(281)]
        model.gps_gallery = torch.tensor(grid, dtype=model.gps_gallery.dtype,
                                         device=model.gps_gallery.device)
    rows = []
    for sample in samples:
        started = time.monotonic()
        row = {"id": sample["id"], "scene": sample["scene"],
               "environment": sample.get("environment"),
               "country": sample.get("country"),
               "camera_location": [sample["latitude"], sample["longitude"]]}
        try:
            path = prepare_image(sample, args.image_dir, args.download)
            points, scores = model.predict(str(path), top_k=min(100, len(model.gps_gallery)))
            candidates = unique_candidates(points, scores)
            for candidate in candidates:
                candidate["distance_km"] = distance_km(
                    (sample["latitude"], sample["longitude"]),
                    (candidate["latitude"], candidate["longitude"]))
            row["candidates"] = candidates
            row["status"] = "ok" if candidates else "empty"
            row["top1_km"] = candidates[0]["distance_km"] if candidates else None
            row["top5_km"] = min((item["distance_km"] for item in candidates), default=None)
        except Exception as exc:
            row["status"] = "error"
            row["error"] = f"{type(exc).__name__}: {exc}"
        row["seconds"] = round(time.monotonic() - started, 1)
        rows.append(row)
        print(f"{row['id']}: {row['status']} top1={row.get('top1_km')} top5={row.get('top5_km')}", flush=True)

    result = {
        "protocol": "Camera location vs. GeoCLIP top five unique coordinates; pinned JPEG dimensions and SHA-256; EXIF stripped",
        "split": args.split,
        "model": "GeoCLIP",
        "gallery": args.gallery,
        "gallery_sha256": hashlib.sha256(model.gps_gallery.detach().cpu().numpy().tobytes()).hexdigest(),
        "manifest_sha256": manifest_sha256,
        "versions": {name: version(name) for name in ("geoclip", "torch", "Pillow")},
        "platform": platform.platform(),
        "summary": summarize(rows),
        "samples": rows,
    }
    output = args.output
    if result["summary"]["error"]:
        output = output.with_name(output.stem + ".failed" + output.suffix)
    output.parent.mkdir(parents=True, exist_ok=True)
    output.write_text(json.dumps(result, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
    print(json.dumps(result["summary"], ensure_ascii=False))
    if result["summary"]["error"]:
        raise SystemExit(f"Evaluation had errors; partial results saved to {output}")


if __name__ == "__main__":
    main()
