"""Local MegaLoc image retrieval; query pixels never leave this process."""

from __future__ import annotations

import hashlib
import importlib.util
import json
import os
import sys
from contextlib import redirect_stdout
from pathlib import Path


def _sha256(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as stream:
        for chunk in iter(lambda: stream.read(1024 * 1024), b""):
            digest.update(chunk)
    return digest.hexdigest()


def rank(query_path: Path, reference_paths: list[Path]) -> dict:
    import torch
    import torchvision.transforms as tfm
    from PIL import Image, ImageOps
    from safetensors.torch import load_file

    repo = Path(os.environ["OSINT_PINBOARD_MEGALOC_REPO"])
    weights = Path(os.environ["OSINT_PINBOARD_MEGALOC_WEIGHTS"])
    source = repo / "megaloc_model.py"
    if not source.is_file() or not weights.is_file():
        raise RuntimeError("MegaLoc code or weights are missing")
    spec = importlib.util.spec_from_file_location("pinboard_local_megaloc", source)
    if spec is None or spec.loader is None:
        raise RuntimeError("MegaLoc model source cannot load")
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    model = module.MegaLoc()
    model.load_state_dict(load_file(str(weights)))
    model.eval()
    transform = tfm.Compose([
        tfm.ToTensor(),
        tfm.Normalize(mean=[0.485, 0.456, 0.406], std=[0.229, 0.224, 0.225]),
        tfm.Resize(size=[322, 322], antialias=True),
    ])

    def descriptor(path: Path):
        with Image.open(path) as original:
            image = ImageOps.exif_transpose(original).convert("RGB")
            tensor = transform(image).unsqueeze(0)
        with torch.inference_mode():
            return model(tensor).squeeze(0)

    query = descriptor(query_path)
    similarities = [float(torch.dot(query, descriptor(path)).item()) for path in reference_paths]
    return {"similarities": similarities, "model": "gberton/MegaLoc",
            "model_code_sha256": _sha256(source), "model_weight_sha256": _sha256(weights),
            "preprocessing": "ImageNet normalization; resize 322x322",
            "note": "Cosine similarity is not a location probability"}


def main() -> int:
    try:
        with redirect_stdout(sys.stderr):
            result = rank(Path(sys.argv[1]), [Path(item) for item in sys.argv[2:]])
        print(json.dumps(result, allow_nan=False))
    except Exception as exc:
        print(json.dumps({"error": f"{type(exc).__name__}: {exc}"}))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
