"""Locally pinned PLONK street model. StreetCLIP terms are CC BY-NC 4.0."""

from __future__ import annotations

import hashlib
import importlib.util
import math
from importlib.metadata import version
from pathlib import Path

from .clues import distance_km


MODEL = "nicolas-dufour/PLONK_OSV_5M"
MODEL_REVISION = "e23229f4dd91d52560e8827f5bb2c68257fa162f"
ENCODER = "geolocal/StreetCLIP"
ENCODER_REVISION = "e3561ba2ad9bf14c9efd6b0092607b8497efbfea"
SEED = 20261203
DIFF_PLONK_VERSION = "0.4"
SAMPLES_PER_IMAGE = 32
STEPS = 80
CFG = 0.0
RADIUS_KM = 25


def seed_for_photo_sha256(digest: str) -> int:
    """Keep benchmark and application samples identical for the same image bytes."""
    if len(digest) != 64 or any(char not in "0123456789abcdef" for char in digest):
        raise ValueError("Invalid photo SHA-256")
    return SEED + int(digest[:8], 16)


def validate_result(result: dict, expected_seed: int) -> None:
    """Reject a malformed worker reply before any candidate reaches the database."""
    if not isinstance(result, dict) or not isinstance(result.get("samples"), list):
        raise RuntimeError("PLONK returned invalid samples")
    if len(result["samples"]) != SAMPLES_PER_IMAGE or result.get("sample_count") != SAMPLES_PER_IMAGE:
        raise RuntimeError("PLONK returned invalid sample count")
    if (result.get("seed") != expected_seed or result.get("steps") != STEPS or
            result.get("cfg") != CFG or result.get("diff_plonk_version") != DIFF_PLONK_VERSION or
            result.get("model") != MODEL or result.get("model_revision") != MODEL_REVISION or
            result.get("encoder") != ENCODER or result.get("encoder_revision") != ENCODER_REVISION or
            not isinstance(result.get("ranking_rule"), str)):
        raise RuntimeError("PLONK worker protocol differs from the application")
    for key in ("model_weight_sha256", "encoder_weight_sha256"):
        value = result.get(key)
        if not isinstance(value, str) or len(value) != 64 or any(char not in "0123456789abcdef" for char in value):
            raise RuntimeError("PLONK returned invalid weight provenance")
    if not isinstance(result.get("candidates"), list) or len(result["candidates"]) > 5:
        raise RuntimeError("PLONK returned invalid candidates")
    for sample in result["samples"]:
        if sample is None:
            continue
        if (not isinstance(sample, list) or len(sample) != 2 or
                any(not isinstance(value, (int, float)) or not math.isfinite(value) for value in sample)):
            raise RuntimeError("PLONK returned non-finite samples")
    for point in result["candidates"]:
        if not isinstance(point, dict):
            raise RuntimeError("PLONK returned invalid candidate")
        try:
            latitude, longitude = float(point["latitude"]), float(point["longitude"])
            support, index = int(point["sample_support"]), int(point["sample_index"])
        except (KeyError, TypeError, ValueError) as exc:
            raise RuntimeError("PLONK returned invalid candidate") from exc
        if (not math.isfinite(latitude) or not math.isfinite(longitude) or
                not -90 <= latitude <= 90 or not -180 <= longitude <= 180 or
                not 1 <= support <= SAMPLES_PER_IMAGE or not 0 <= index < len(result["samples"])):
            raise RuntimeError("PLONK returned invalid candidate")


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
    """Use exact cached snapshots; never load a moving main branch."""
    model_dir, encoder_dir = check_pinned_cache()
    import torch
    import plonk.pipe as plonk_pipe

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


def check_pinned_cache() -> tuple[str, str]:
    """Check the exact packages and checkpoint files before queuing automatic work."""
    if version("diff-plonk") != DIFF_PLONK_VERSION:
        raise RuntimeError(f"PLONK requires diff-plonk=={DIFF_PLONK_VERSION}")
    from huggingface_hub import snapshot_download
    if importlib.util.find_spec("plonk") is None:
        raise RuntimeError("Install diff-plonk==0.4 in the PLONK Python environment")

    model_dir = snapshot_download(MODEL, revision=MODEL_REVISION, local_files_only=True)
    encoder_dir = snapshot_download(ENCODER, revision=ENCODER_REVISION, local_files_only=True)
    if MODEL_REVISION not in Path(model_dir).parts or ENCODER_REVISION not in Path(encoder_dir).parts:
        raise RuntimeError("Pinned PLONK checkpoint revisions are not cached")
    if not (Path(model_dir) / "model.safetensors").is_file() or not (Path(encoder_dir) / "pytorch_model.bin").is_file():
        raise RuntimeError("Pinned PLONK or StreetCLIP weights are incomplete")
    return model_dir, encoder_dir


def predict_pinned(path: Path, seed: int) -> dict:
    import torch
    from PIL import Image, ImageOps

    model = load_pinned_plonk()
    with Image.open(path) as image:
        samples = model(ImageOps.exif_transpose(image).convert("RGB"), batch_size=SAMPLES_PER_IMAGE,
                        num_steps=STEPS, cfg=CFG, generator=torch.Generator().manual_seed(seed))
    raw = samples.tolist()
    clean = [point if len(point) == 2 and all(math.isfinite(value) for value in point)
             else None for point in raw]
    return {"candidates": rank_samples(raw), "samples": clean, "seed": seed,
            "cfg": CFG, "diff_plonk_version": DIFF_PLONK_VERSION,
            "model": MODEL, "model_revision": MODEL_REVISION,
            "model_weight_sha256": sha256_file(Path(model.model_path) / "model.safetensors"),
            "encoder": ENCODER, "encoder_revision": ENCODER_REVISION,
            "encoder_weight_sha256": sha256_file(Path(model.pinned_encoder_dir) / "pytorch_model.bin"),
            "steps": STEPS, "sample_count": SAMPLES_PER_IMAGE,
            "ranking_rule": f"{RADIUS_KM}-km neighborhood density"}
