"""Evaluate Florence-2 clue presence on manually inspected, pinned photos.

This measures only coarse image-level building/text presence and a few explicitly
annotated text strings. It is not a bounding-box or general OCR benchmark.
"""

from __future__ import annotations

import argparse
import json
import platform
import time
from importlib.metadata import version
from pathlib import Path

from scripts.evaluate_geoclip import prepare_image
from osint_pinboard.visual import MODEL_ID, inspect_visual


def summarize(rows: list[dict]) -> dict:
    valid = [row for row in rows if row["status"] == "ok"]
    text_evaluable = [row for row in valid if row["text_expected"] is not None]
    building_evaluable = [row for row in valid if row["building_expected"] is not None]
    return {
        "total": len(rows), "ok": len(valid), "error": len(rows) - len(valid),
        "text_presence_evaluable": len(text_evaluable),
        "text_presence_correct": sum(row["text_detected"] == row["text_expected"] for row in text_evaluable),
        "false_text_on_negative": sum(row["text_detected"] for row in text_evaluable if row["text_expected"] is False),
        "expected_strings": sum(len(row["expected_texts"]) for row in valid),
        "expected_string_hits": sum(len(row["expected_text_hits"]) for row in valid),
        "building_presence_correct": sum(row["building_detected"] == row["building_expected"] for row in building_evaluable),
        "building_presence_evaluable": len(building_evaluable),
    }


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--manifest", type=Path, default=Path("docs/geoclip-holdout-manifest.json"))
    parser.add_argument("--image-dir", type=Path, default=Path("/tmp/osint-geoclip-holdout"))
    parser.add_argument("--output", type=Path, default=Path("/tmp/osint-geoclip-holdout/visual-results.json"))
    args = parser.parse_args()
    samples = json.loads(args.manifest.read_text(encoding="utf-8"))
    rows = []
    for sample in samples:
        truth = sample["visual_truth"]
        row = {"id": sample["id"], "scene": sample["scene"], "environment": sample["environment"],
               "text_expected": truth["text_present"], "expected_texts": truth["expected_texts"],
               "building_expected": truth["building_present"]}
        started = time.monotonic()
        try:
            path = prepare_image(sample, args.image_dir, download=False)
            output = inspect_visual(path)
            clues = output["clues"]
            text_clues = [item["label"] for item in clues if item["kind"] in {"text", "sign_text"}]
            building_clues = [item["label"] for item in clues if item["kind"] == "building"]
            normalized_texts = {" ".join(label.casefold().split()) for label in text_clues}
            row.update(status="ok", model_revision=output.get("revision"),
                       text_clues=text_clues, building_clues=building_clues,
                       text_detected=bool(text_clues), building_detected=bool(building_clues),
                       expected_text_hits=[needle for needle in truth["expected_texts"]
                                           if " ".join(needle.casefold().split()) in normalized_texts])
        except Exception as exc:
            row.update(status="error", error=f"{type(exc).__name__}: {exc}")
        row["seconds"] = round(time.monotonic() - started, 1)
        rows.append(row)
        print(f"{row['id']}: {row['status']} text={row.get('text_clues')} buildings={len(row.get('building_clues', []))}", flush=True)
    result = {"protocol": "Pinned EXIF-stripped images; manually annotated image-level text/building presence and exact visible string(s)",
              "model": MODEL_ID, "versions": {name: version(name) for name in ("torch", "transformers", "Pillow")},
              "platform": platform.platform(), "summary": summarize(rows), "samples": rows,
              "truth_corrections": {sample["id"]: sample["visual_truth"]["correction_note"]
                                    for sample in samples if "correction_note" in sample["visual_truth"]}}
    output_path = args.output
    if result["summary"]["error"]:
        output_path = output_path.with_name(output_path.stem + ".failed" + output_path.suffix)
    output_path.parent.mkdir(parents=True, exist_ok=True)
    output_path.write_text(json.dumps(result, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    print(json.dumps(result["summary"], ensure_ascii=False))
    if result["summary"]["error"]:
        raise SystemExit(f"Evaluation had errors; partial results saved to {output_path}")


if __name__ == "__main__":
    main()
