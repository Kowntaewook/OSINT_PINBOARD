"""Local visual clue extraction with an optional Florence-2 worker."""

from __future__ import annotations

import importlib.util
from importlib import metadata
import json
import math
import os
import re
import subprocess
import sys
from pathlib import Path
from typing import Any


MODEL_ID = "florence-community/Florence-2-base-ft"
TASKS = {
    "caption": "<MORE_DETAILED_CAPTION>",
    "regions": "<DENSE_REGION_CAPTION>",
    "ocr": "<OCR_WITH_REGION>",
    "grounding": "<CAPTION_TO_PHRASE_GROUNDING>",
}
ROAD_TEXT = re.compile(r"\b(speed|limit|stop|yield|one way|no parking)\b|속도|제한|정지|일방통행", re.I)
GENERIC_PLACE_WORDS = {"a", "an", "the", "building", "tower", "bridge", "church", "temple",
                       "house", "statue", "monument", "landmark", "facade"}


def named_visual_phrase(kind: str, label: str) -> str | None:
    """Use only plausible proper names for optional place lookup."""
    if kind not in {"building", "landmark"}:
        return None
    label = " ".join(label.split())
    words = re.findall(r"[^\W\d_][^\W_'-]*", label)
    if not 1 <= len(words) <= 8 or len(label) > 80:
        return None
    capitals = [word for word in words if word[0].isupper() and word.casefold() not in {"a", "an", "the"}]
    significant = [word for word in capitals if word.casefold() not in GENERIC_PLACE_WORDS]
    named_building = kind == "building" and len(capitals) == 1 and any(
        word.casefold() in GENERIC_PLACE_WORDS for word in words)
    if not significant or (kind == "building" and len(capitals) < 2 and not named_building):
        return None
    return label


def vision_available() -> bool:
    python = os.environ.get("OSINT_PINBOARD_VISION_PYTHON", sys.executable)
    if python == sys.executable:
        if not all(importlib.util.find_spec(name) for name in ("torch", "transformers")):
            return False
        try:
            return tuple(int(part) for part in metadata.version("transformers").split(".")[:2]) >= (4, 56)
        except (metadata.PackageNotFoundError, ValueError):
            return False
    try:
        result = subprocess.run(
            [python, "-c", "import importlib.metadata as m, importlib.util as u, sys; "
             "sys.exit(0 if all(u.find_spec(n) for n in ('torch', 'transformers', 'osint_pinboard')) "
             "and tuple(map(int, m.version('transformers').split('.')[:2])) >= (4, 56) else 1)"],
            capture_output=True, timeout=10, check=False,
        )
        return result.returncode == 0
    except (OSError, subprocess.TimeoutExpired):
        return False


def inspect_visual(path: Path) -> dict[str, Any]:
    """Keep model loading and failures outside the API process."""
    python = os.environ.get("OSINT_PINBOARD_VISION_PYTHON", sys.executable)
    try:
        result = subprocess.run([python, "-m", "osint_pinboard.vision_worker", str(path)],
                                capture_output=True, text=True, timeout=360, check=False)
    except subprocess.TimeoutExpired as exc:
        raise RuntimeError("Florence-2 timed out after 360 seconds") from exc
    except OSError as exc:
        raise RuntimeError(f"Florence-2 worker could not start: {exc}") from exc
    if result.returncode != 0:
        raise RuntimeError((result.stderr or result.stdout).strip()[-600:] or "Florence-2 failed")
    try:
        data = json.loads(result.stdout.strip().splitlines()[-1])
    except (ValueError, IndexError) as exc:
        raise RuntimeError("Florence-2 returned invalid JSON") from exc
    if not isinstance(data, dict) or not isinstance(data.get("clues"), list):
        raise RuntimeError("Florence-2 returned invalid clues")
    return data


def _box(value: Any, width: int, height: int) -> list[int] | None:
    if not isinstance(value, (list, tuple)) or len(value) not in (4, 8):
        return None
    try:
        numbers = [float(part) for part in value]
    except (TypeError, ValueError):
        return None
    if not all(math.isfinite(part) for part in numbers):
        return None
    if len(numbers) == 8:
        xs, ys = numbers[::2], numbers[1::2]
        left, top, right, bottom = min(xs), min(ys), max(xs), max(ys)
    else:
        left, top, right, bottom = numbers
    left, right = max(0, min(width, round(left))), max(0, min(width, round(right)))
    top, bottom = max(0, min(height, round(top))), max(0, min(height, round(bottom)))
    return [left, top, right, bottom] if right > left and bottom > top else None


def _kind(label: str) -> str | None:
    lower = label.casefold()
    if any(term in lower for term in ("road sign", "street sign", "traffic sign", "stop sign",
                                     "speed limit", "one way sign", "yield sign", "parking sign")):
        return "road_sign"
    if any(term in lower for term in ("shop sign", "store sign", "storefront sign", "signboard",
                                     "billboard", "business sign", "advertisement sign")):
        return "storefront_sign"
    if any(term in lower for term in ("monument", "landmark", "statue")):
        return "landmark"
    if any(term in lower for term in ("building", "facade", "storefront", "skyscraper",
                                     "church", "temple", "tower", "house", "architecture")):
        return "building"
    if re.search(r"\bsigns?\b|\bsignage\b", lower):
        return "sign"
    return None


def _overlap(first: list[int], second: list[int]) -> float:
    left, top = max(first[0], second[0]), max(first[1], second[1])
    right, bottom = min(first[2], second[2]), min(first[3], second[3])
    intersection = max(0, right - left) * max(0, bottom - top)
    area = (first[2] - first[0]) * (first[3] - first[1])
    return intersection / area if area else 0.0


def _iou(first: list[int], second: list[int]) -> float:
    left, top = max(first[0], second[0]), max(first[1], second[1])
    right, bottom = min(first[2], second[2]), min(first[3], second[3])
    intersection = max(0, right - left) * max(0, bottom - top)
    first_area = (first[2] - first[0]) * (first[3] - first[1])
    second_area = (second[2] - second[0]) * (second[3] - second[1])
    return intersection / (first_area + second_area - intersection) if intersection else 0.0


def build_clues(raw: dict[str, Any], width: int, height: int,
                model: str = MODEL_ID, revision: str | None = None) -> list[dict[str, Any]]:
    """Turn model output into bounded, unverified clues with pixel coordinates."""
    if not (1 <= width <= 50000 and 1 <= height <= 50000):
        raise ValueError("Invalid image dimensions")
    clues: list[dict[str, Any]] = []
    seen: set[tuple[str, str, tuple[int, ...] | None]] = set()

    def add(kind: str, label: str, box: list[int] | None, task: str,
            basis: str, supporting_text: str | None = None) -> None:
        label = " ".join(label.split())[:1000]
        if not label:
            return
        key = (kind, label.casefold(), tuple(box) if box else None)
        if key in seen or len(clues) >= 100:
            return
        if box and kind not in {"text", "sign_text"} and any(
                       clue["kind"] == kind and clue["bbox"] and _iou(box, clue["bbox"]) >= 0.8
                       for clue in clues):
            return
        seen.add(key)
        evidence = {"model": model, "revision": revision, "task": task,
                    "classification_basis": basis, "coordinate_system": "pixels",
                    "image_width": width, "image_height": height}
        if supporting_text:
            evidence["supporting_text"] = supporting_text[:200]
        clues.append({"kind": kind, "label": label, "bbox": box, "evidence": evidence})

    caption = raw.get("caption")
    if isinstance(caption, str):
        add("scene", caption, None, TASKS["caption"], "model_caption")

    ocr_rows: list[tuple[str, list[int]]] = []
    rows = raw.get("ocr")
    if isinstance(rows, list):
        for row in rows[:80]:
            if isinstance(row, dict) and isinstance(row.get("label"), str):
                box = _box(row.get("bbox"), width, height)
                if box and box[2] - box[0] >= 3 and box[3] - box[1] >= 3:
                    ocr_rows.append((row["label"], box))

    sign_boxes: list[list[int]] = []
    building_boxes: list[tuple[list[int], str]] = []
    specific_kinds: set[str] = set()
    for field in ("regions", "grounding"):
        rows = raw.get(field)
        if isinstance(rows, list):
            for row in rows[:80]:
                if isinstance(row, dict) and isinstance(row.get("label"), str):
                    box = _box(row.get("bbox"), width, height)
                    kind = _kind(row["label"])
                    if kind and box and (box[2] - box[0]) * (box[3] - box[1]) < 0.98 * width * height:
                        specific_kinds.add(kind)
    for field in ("regions", "grounding"):
        rows = raw.get(field)
        if not isinstance(rows, list):
            continue
        for row in rows[:80]:
            if not isinstance(row, dict) or not isinstance(row.get("label"), str):
                continue
            box = _box(row.get("bbox"), width, height)
            kind = _kind(row["label"])
            if kind and box:
                if ((box[2] - box[0]) * (box[3] - box[1]) >= 0.98 * width * height
                        and kind in specific_kinds):
                    continue
                basis = "model_region_label"
                supporting_text = None
                if kind == "sign":
                    nearby_text = " ".join(text for text, text_box in ocr_rows
                                           if _overlap(text_box, box) >= 0.5)
                    if ROAD_TEXT.search(nearby_text):
                        kind = "road_sign"
                        basis = "road_wording_in_region_ocr"
                        supporting_text = nearby_text
                if kind == "sign" and any(_overlap(box, sign) >= 0.8 for sign in sign_boxes):
                    continue
                add(kind, row["label"], box, TASKS[field], basis, supporting_text)
                if kind in {"road_sign", "storefront_sign", "sign"}:
                    sign_boxes.append(box)
                if kind == "building":
                    building_boxes.append((box, row["label"]))

    for label, box in ocr_rows:
        in_sign = any(_overlap(box, sign) >= 0.5 for sign in sign_boxes)
        named_on_building = len(label.strip()) >= 4 and any(
            _overlap(box, building) >= 0.8 and
            (label.casefold() in description.casefold() or
             isinstance(caption, str) and label.casefold() in caption.casefold())
            for building, description in building_boxes)
        kind = "sign_text" if in_sign or named_on_building else "text"
        basis = "text_inside_sign_region" if in_sign else "text_matches_building_description" if named_on_building else "model_ocr"
        add(kind, label, box, TASKS["ocr"], basis)
    return clues
