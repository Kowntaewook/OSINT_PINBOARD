"""Evaluate PLONK's sampled street locations with a fixed density ranking rule."""

from __future__ import annotations

import argparse
import json
import platform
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
    parser.add_argument("--split", choices=("development", "final", "final_v2", "final_v3"), default="development")
    args = parser.parse_args()
    import hashlib
    manifest_sha256 = hashlib.sha256(args.manifest.read_bytes()).hexdigest()
    photos = [row for row in json.loads(args.manifest.read_text(encoding="utf-8"))
              if row["split"] == args.split]
    if len(photos) != 60:
        raise ValueError(f"Expected 60 {args.split} photos, got {len(photos)}")

    import torch

    model = load_pinned_plonk()
    rows = []
    for photo in photos:
        started = time.monotonic()
        row = {"id": photo["id"], "scene": photo["scene"], "environment": photo["environment"],
               "country": photo["country"], "camera_location": [photo["latitude"], photo["longitude"]],
               "input_sha256": photo["input_sha256"], "seed": seed_for_photo_sha256(photo["input_sha256"])}
        try:
            path = prepare_image(photo, args.image_dir, False)
            with Image.open(path) as image:
                samples = model(image.convert("RGB"), batch_size=SAMPLES_PER_IMAGE,
                                num_steps=STEPS, generator=torch.Generator().manual_seed(row["seed"]))
            raw = samples.tolist()
            candidates = rank_samples(raw)
            for candidate in candidates:
                candidate["distance_km"] = distance_km(
                    (photo["latitude"], photo["longitude"]),
                    (candidate["latitude"], candidate["longitude"]))
            row.update({"status": "ok" if candidates else "empty", "samples": raw,
                        "candidates": candidates,
                        "top1_km": candidates[0]["distance_km"] if candidates else None,
                        "top5_km": min((candidate["distance_km"] for candidate in candidates), default=None)})
        except Exception as exc:
            row.update({"status": "error", "error": f"{type(exc).__name__}: {exc}"})
        row["seconds"] = round(time.monotonic() - started, 2)
        rows.append(row)
        print(f"{photo['id']}: {row['status']} top1={row.get('top1_km')} top5={row.get('top5_km')}", flush=True)
    result = {"protocol": "32 seeded samples, 80 steps, 25-km density-ranked medoids, five distinct candidates",
              "model": MODEL, "model_revision": MODEL_REVISION,
              "encoder": ENCODER, "encoder_revision": ENCODER_REVISION,
              "model_weight_sha256": sha256_file(Path(model.model_path) / "model.safetensors"),
              "encoder_weight_sha256": sha256_file(Path(model.pinned_encoder_dir) / "pytorch_model.bin"),
              "manifest_sha256": manifest_sha256,
              "versions": {name: version(name) for name in ("diff-plonk", "torch", "transformers", "Pillow")},
              "platform": platform.platform(), "split": args.split, "summary": summarize(rows), "samples": rows}
    output = args.output.with_name(args.output.stem + ".failed.json") if result["summary"]["error"] else args.output
    output.parent.mkdir(parents=True, exist_ok=True)
    output.write_text(json.dumps(result, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
    print(json.dumps({k: v for k, v in result["summary"].items() if not k.startswith("by_")}), flush=True)
    if result["summary"]["error"]:
        raise SystemExit(f"Errors in evaluation; partial results saved to {output}")


if __name__ == "__main__":
    main()
