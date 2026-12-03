"""Evaluate PLONK's sampled street locations with a fixed density ranking rule."""

from __future__ import annotations

import argparse
import json
import math
import platform
import statistics
import time
from importlib.metadata import version
from pathlib import Path

from PIL import Image

from osint_pinboard.clues import distance_km
from osint_pinboard.plonk_model import (ENCODER, ENCODER_REVISION, MODEL, MODEL_REVISION,
                                       RADIUS_KM, SAMPLES_PER_IMAGE, SEED, STEPS,
                                       load_pinned_plonk, rank_samples, seed_for_photo_sha256, sha256_file)
from scripts.evaluate_geoclip import prepare_image, summarize

def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--manifest", type=Path, default=Path("docs/street-evaluation-manifest.json"))
    parser.add_argument("--image-dir", type=Path, default=Path("/tmp/osint-street-evaluation"))
    parser.add_argument("--output", type=Path, default=Path("/tmp/osint-street-evaluation/plonk-development.json"))
    parser.add_argument("--split", choices=("development", "final", "final_v2", "final_v3"),
                        default="development", help="Select a 60-photo street benchmark split")
    parser.add_argument("--all", action="store_true", help="Evaluate every row of a custom manifest")
    parser.add_argument("--cfg", type=float, default=0.0,
                        help="Classifier-free guidance scale (historical baseline: 0)")
    parser.add_argument("--sample-count", type=int, default=SAMPLES_PER_IMAGE,
                        help="Number of generated coordinates per image (historical baseline: 32)")
    args = parser.parse_args()
    if not 0 <= args.cfg <= 10 or not 1 <= args.sample_count <= 1024:
        parser.error("cfg must be 0–10 and sample-count must be 1–1024")
    import hashlib
    manifest_sha256 = hashlib.sha256(args.manifest.read_bytes()).hexdigest()
    photos = json.loads(args.manifest.read_text(encoding="utf-8"))
    if args.all:
        if not photos:
            raise ValueError("Manifest contains no photos")
    else:
        photos = [row for row in photos if row.get("split") == args.split]
        if len(photos) != 60:
            raise ValueError(f"Expected 60 {args.split} photos, got {len(photos)}")

    import torch

    model = load_pinned_plonk()
    rows = []
    for photo in photos:
        started = time.monotonic()
        row = {"id": photo["id"], "scene": photo["scene"], "environment": photo.get("environment"),
               "country": photo.get("country"), "camera_location": [photo["latitude"], photo["longitude"]],
               "input_sha256": photo["input_sha256"], "seed": seed_for_photo_sha256(photo["input_sha256"])}
        try:
            path = prepare_image(photo, args.image_dir, False)
            with Image.open(path) as image:
                samples = model(image.convert("RGB"), batch_size=args.sample_count,
                                num_steps=STEPS, cfg=args.cfg,
                                generator=torch.Generator().manual_seed(row["seed"]))
            raw = samples.tolist()
            candidates = rank_samples(raw)
            raw_distances = [distance_km((photo["latitude"], photo["longitude"]), point)
                             for point in raw if len(point) == 2 and
                             all(math.isfinite(value) for value in point) and
                             -90 <= point[0] <= 90 and -180 <= point[1] <= 180]
            for candidate in candidates:
                candidate["distance_km"] = distance_km(
                    (photo["latitude"], photo["longitude"]),
                    (candidate["latitude"], candidate["longitude"]))
            row.update({"status": "ok" if candidates else "empty", "samples": raw,
                        "candidates": candidates,
                        "raw_best_km": min(raw_distances, default=None),
                        "top1_km": candidates[0]["distance_km"] if candidates else None,
                        "top5_km": min((candidate["distance_km"] for candidate in candidates), default=None)})
        except Exception as exc:
            row.update({"status": "error", "error": f"{type(exc).__name__}: {exc}"})
        row["seconds"] = round(time.monotonic() - started, 2)
        rows.append(row)
        print(f"{photo['id']}: {row['status']} top1={row.get('top1_km')} top5={row.get('top5_km')}", flush=True)
    summary = summarize(rows)
    raw_best = [row["raw_best_km"] for row in rows if row.get("raw_best_km") is not None]
    summary["raw_sample_hits_25km"] = sum(value <= 25 for value in raw_best)
    summary["raw_sample_median_km"] = round(statistics.median(raw_best), 3) if raw_best else None
    result = {"protocol": f"{args.sample_count} seeded samples, 80 steps, cfg={args.cfg}, 25-km density-ranked medoids, five distinct candidates",
              "cfg": args.cfg, "sample_count": args.sample_count,
              "model": MODEL, "model_revision": MODEL_REVISION,
              "encoder": ENCODER, "encoder_revision": ENCODER_REVISION,
              "model_weight_sha256": sha256_file(Path(model.model_path) / "model.safetensors"),
              "encoder_weight_sha256": sha256_file(Path(model.pinned_encoder_dir) / "pytorch_model.bin"),
              "manifest_sha256": manifest_sha256,
              "versions": {name: version(name) for name in ("diff-plonk", "torch", "transformers", "Pillow")},
              "platform": platform.platform(), "split": None if args.all else args.split,
              "summary": summary, "samples": rows}
    output = args.output.with_name(args.output.stem + ".failed.json") if result["summary"]["error"] else args.output
    output.parent.mkdir(parents=True, exist_ok=True)
    output.write_text(json.dumps(result, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
    print(json.dumps({k: v for k, v in result["summary"].items() if not k.startswith("by_")}), flush=True)
    if result["summary"]["error"]:
        raise SystemExit(f"Errors in evaluation; partial results saved to {output}")


if __name__ == "__main__":
    main()
