"""Florence-2 inference isolated from the API process."""

from __future__ import annotations

import json
import sys
from contextlib import redirect_stdout
from pathlib import Path
from typing import Any

from PIL import Image, ImageOps

from .visual import MODEL_ID, TASKS, build_clues


def _rows(value: Any, boxes: str = "bboxes") -> list[dict[str, Any]]:
    if not isinstance(value, dict):
        return []
    labels, bboxes = value.get("labels"), value.get(boxes)
    if not isinstance(labels, list) or not isinstance(bboxes, list):
        return []
    return [{"label": label, "bbox": box} for label, box in zip(labels, bboxes)][:80]


def main(argv: list[str] | None = None) -> int:
    args = argv if argv is not None else sys.argv[1:]
    if len(args) != 1:
        print("Usage: python -m osint_pinboard.vision_worker PHOTO", file=sys.stderr)
        return 2
    try:
        import torch
        from transformers import AutoProcessor, Florence2ForConditionalGeneration

        with Image.open(Path(args[0])) as source:
            image = ImageOps.exif_transpose(source).convert("RGB")
        device = "cuda" if torch.cuda.is_available() else "mps" if torch.backends.mps.is_available() else "cpu"
        with redirect_stdout(sys.stderr):
            processor = AutoProcessor.from_pretrained(MODEL_ID)
            model = Florence2ForConditionalGeneration.from_pretrained(MODEL_ID).to(device).eval()
        revision = getattr(model.config, "_commit_hash", None)

        def infer(task: str, query: str = "", max_tokens: int = 384) -> Any:
            prompt = task + query
            with redirect_stdout(sys.stderr), torch.inference_mode():
                inputs = processor(text=prompt, images=image, return_tensors="pt")
                inputs = {name: value.to(device) for name, value in inputs.items()}
                generated = model.generate(**inputs, max_new_tokens=max_tokens, num_beams=3)
                text = processor.batch_decode(generated, skip_special_tokens=False)[0]
                return processor.post_process_generation(text, task=task, image_size=image.size).get(task)

        caption = infer(TASKS["caption"], max_tokens=160)
        raw = {
            "caption": caption,
            "regions": _rows(infer(TASKS["regions"])),
            "grounding": _rows(infer(TASKS["grounding"], caption)) if isinstance(caption, str) and caption else [],
            "ocr": _rows(infer(TASKS["ocr"]), "quad_boxes"),
        }
        clues = build_clues(raw, image.width, image.height, revision=revision)
        print(json.dumps({"model": MODEL_ID, "revision": revision, "clues": clues}, ensure_ascii=False))
        return 0
    except Exception as exc:
        print(f"{type(exc).__name__}: {exc}", file=sys.stderr)
        return 1


if __name__ == "__main__":
    raise SystemExit(main())
