"""Evaluate PLONK's sampled street locations with a fixed density ranking rule."""

from __future__ import annotations

import argparse
import hashlib
import json
import math
import platform
import time
from importlib.metadata import version
from pathlib import Path

from PIL import Image

from osint_pinboard.clues import distance_km
from scripts.evaluate_geoclip import prepare_image, summarize


MODEL = "nicolas-dufour/PLONK_OSV_5M"
MODEL_REVISION = "e23229f4dd91d52560e8827f5bb2c68257fa162f"
ENCODER = "geolocal/StreetCLIP"
ENCODER_REVISION = "e3561ba2ad9bf14c9efd6b0092607b8497efbfea"
SEED = 20261203
SAMPLES_PER_IMAGE = 32
STEPS = 80
RADIUS_KM = 25


def sha256_file(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as stream:
        for chunk in iter(lambda: stream.read(1024 * 1024), b""):
            digest.update(chunk)
    return digest.hexdigest()


def rank_samples(samples: list[list[float]], limit: int = 5) -> list[dict]:
    valid = [(index, float(point[0]), float(point[1])) for index, point in enumerate(samples)
             if len(point) == 2 and all(math.isfinite(float(value)) for value in point)
             and -90 <= float(point[0]) <= 90 and -180 <= float(point[1]) <= 180]
    remaining = {index for index, _, _ in valid}
    by_index = {index: (lat, lon) for index, lat, lon in valid}
    ranked = []
    while remaining and len(ranked) < limit:
        choices = []
        for index in remaining:
            neighbors = [(other, distance_km(by_index[index], by_index[other]))
                         for other in remaining]
            local = [(other, distance) for other, distance in neighbors if distance <= RADIUS_KM]
            choices.append((-len(local), sum(distance for _, distance in local), index, local))
        _, _, selected, local = min(choices)
        latitude, longitude = by_index[selected]
        ranked.append({"latitude": latitude, "longitude": longitude,
                       "sample_support": len(local), "sample_index": selected})
        remaining.difference_update(other for other, _ in local)
    return ranked


def load_pinned_plonk():
    """Load both checkpoints from exact cached revisions, never a moving main branch."""
    import torch
    from huggingface_hub import snapshot_download
    import plonk.pipe as plonk_pipe

    model_dir = snapshot_download(MODEL, revision=MODEL_REVISION, local_files_only=True)
    encoder_dir = snapshot_download(ENCODER, revision=ENCODER_REVISION, local_files_only=True)
    if MODEL_REVISION not in Path(model_dir).parts or ENCODER_REVISION not in Path(encoder_dir).parts:
        raise RuntimeError("Pinned model revision is not cached")

    class PinnedStreetClip(plonk_pipe.StreetClipFeatureExtractor):
        def __init__(self, device=torch.device("cpu")):
            self.device = device
            self.emb_model = plonk_pipe.CLIPVisionModel.from_pretrained(encoder_dir).to(device)
            self.processor = plonk_pipe.CLIPProcessor.from_pretrained(encoder_dir)

    plonk_pipe.MODELS[model_dir] = plonk_pipe.MODELS[MODEL]
    plonk_pipe.StreetClipFeatureExtractor = PinnedStreetClip
    pipeline = plonk_pipe.PlonkPipeline(model_dir, device=torch.device("cpu"))
    pipeline.pinned_encoder_dir = encoder_dir
    return pipeline


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--manifest", type=Path, default=Path("docs/street-evaluation-manifest.json"))
    parser.add_argument("--image-dir", type=Path, default=Path("/tmp/osint-street-evaluation"))
    parser.add_argument("--output", type=Path, default=Path("/tmp/osint-street-evaluation/plonk-development.json"))
    parser.add_argument("--split", choices=("development", "final", "final_v2"), default="development")
    args = parser.parse_args()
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
               "input_sha256": photo["input_sha256"], "seed": SEED + int(photo["id"])}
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
