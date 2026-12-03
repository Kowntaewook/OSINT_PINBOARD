"""Rehearse four pinned Commons uploads through the local Pinboard service."""

from __future__ import annotations

import argparse
import hashlib
import json
import os
from pathlib import Path
from zipfile import ZipFile

from osint_pinboard.service import Pinboard


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--manifest", type=Path, default=Path("docs/public-photo-v2-manifest.json"))
    parser.add_argument("--image-dir", type=Path, default=Path("/tmp/osint-public-photo-v2"))
    parser.add_argument("--data-dir", type=Path, default=Path("/tmp/osint-public-photo-v2-app"))
    parser.add_argument("--output", type=Path, default=Path("docs/public-photo-v2-workflow-results.json"))
    parser.add_argument("--visual-hf-home", type=Path,
                        help="Hugging Face cache containing Florence-2, if separate from PLONK's cache")
    parser.add_argument("--reuse-analysis", action="store_true",
                        help="Read completed photo analysis from an existing temporary case")
    args = parser.parse_args()
    manifest = json.loads(args.manifest.read_text(encoding="utf-8"))
    selected = [next(item for item in manifest if item["scene"] == scene) for scene in
                ("daylight_street", "night_street", "nature", "interior")]
    board = Pinboard(args.data_dir)
    try:
        case = next((item for item in board.store.list_cases()
                     if item["title"] == "Pinned public-photo workflow v2"), None)
        if case is None:
            case = board.store.create_case("Pinned public-photo workflow v2", "Four EXIF-free Commons images")
        imported = []
        for sample in selected:
            data = (args.image_dir / f"{sample['id']}.jpg").read_bytes()
            if hashlib.sha256(data).hexdigest() != sample["input_sha256"]:
                raise ValueError(f"Input checksum mismatch: {sample['id']}")
            photo = board.store.find_photo(case["id"], sample["input_sha256"])
            if photo is None:
                photo = board.add_photo(case["id"], f"{sample['id']}.jpg", data)
            imported.append((sample, photo))
            print(f"{sample['id']}: imported", flush=True)
    finally:
        board.close()  # Wait for the app's automatic PLONK queue.

    if args.visual_hf_home:
        os.environ["HF_HOME"] = str(args.visual_hf_home)
    board = Pinboard(args.data_dir)
    try:
        rows = []
        for sample, photo in imported:
            if not args.reuse_analysis:
                board.inspect_photo(photo["id"])
                board.predict_geoclip_photo(photo["id"])
            snapshot = board.snapshot(case["id"])
            stored_photo = next(item for item in snapshot["photos"] if item["id"] == photo["id"])
            locations = [item for item in snapshot["locations"] if item["photo_id"] == photo["id"]]
            runs = [item for item in snapshot["runs"] if item.get("subject_id") == photo["entity_id"]]
            visual_runs = [item for item in runs if item["provider"] == "florence2"]
            geo_runs = [item for item in runs if item["provider"] == "geoclip"]
            if not visual_runs or not geo_runs or visual_runs[-1]["status"] != "ok" or geo_runs[-1]["status"] != "ok":
                raise RuntimeError(f"Missing completed visual or GeoCLIP analysis: {sample['id']}")
            visual_clues = [clue for clue in snapshot["visual_clues"] if clue["photo_id"] == photo["id"]]
            rows.append({
                "id": sample["id"], "scene": sample["scene"],
                "input_sha256": sample["input_sha256"],
                "photo_id": photo["id"], "ocr_status": stored_photo["ocr_status"],
                "ocr_text": stored_photo["ocr_text"],
                "visual_status": visual_runs[-1]["status"],
                "visual_clues": [{"kind": clue["kind"], "label": clue["label"]}
                                 for clue in visual_clues],
                "geoclip_status": geo_runs[-1]["status"],
                "candidate_counts": {method: sum(item["method"] == method for item in locations)
                                     for method in ("exif", "plonk", "geoclip")},
                "model_candidates": {method: [{"latitude": item["latitude"], "longitude": item["longitude"],
                                                "rank": item["evidence"].get("rank")}
                                               for item in sorted((loc for loc in locations if loc["method"] == method),
                                                                  key=lambda loc: loc["evidence"].get("rank", 999))]
                                     for method in ("plonk", "geoclip")},
                "run_statuses": [{"provider": item["provider"], "status": item["status"]} for item in runs],
            })
            print(f"{sample['id']}: inspected, {len(visual_clues)} visual clues, "
                  f"{len(locations)} location candidates", flush=True)
        export_path = args.data_dir / "public-photo-v2-case.zip"
        board.export_bundle(case["id"], export_path)
        with ZipFile(export_path) as archive:
            if archive.testzip() is not None:
                raise RuntimeError("ZIP CRC failed")
            bundle = json.loads(archive.read("manifest.json"))
            if len(bundle["photos"]) != len(selected):
                raise RuntimeError("Export photo count differs")
            for photo in bundle["photos"]:
                content = archive.read(f"photos/{photo['stored_name']}")
                if hashlib.sha256(content).hexdigest() != photo["sha256"]:
                    raise RuntimeError("Export photo checksum differs")
        result = {"purpose": "Four-scene local app workflow; no model accuracy claim",
                  "manifest_sha256": hashlib.sha256(args.manifest.read_bytes()).hexdigest(),
                  "case_id": case["id"], "export_photo_count": len(bundle["photos"]),
                  "export_integrity": "ok", "samples": rows}
        args.output.write_text(json.dumps(result, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
        print(f"Export verified: {export_path}", flush=True)
    finally:
        board.close()


if __name__ == "__main__":
    main()
