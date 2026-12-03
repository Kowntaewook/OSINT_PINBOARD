from __future__ import annotations

import hashlib
import json
import os
import re
import secrets
import shutil
from concurrent.futures import ThreadPoolExecutor, as_completed
from pathlib import Path
from typing import Any
from zipfile import ZIP_DEFLATED, ZipFile

from . import __version__
from .atomic import atomic_file
from .clues import distance_km, ocr_phrases, search_wikipedia_places
from .db import Store, now
from .photos import (MAX_PHOTO_BYTES, analyze_photo, geoclip_available, image_type,
                     plonk_available, predict_locations, predict_plonk_locations, validate_photo)
from .location_evidence import compare_photo_locations
from .plonk_model import seed_for_photo_sha256, validate_result as validate_plonk_result
from .providers import PROVIDERS
from .subjects import detect, normalize
from .social import scan_bluesky_author
from .types import LookupResult
from .visual import inspect_visual, named_visual_phrase, vision_available


def default_data_dir() -> Path:
    return Path(os.environ.get("OSINT_PINBOARD_DATA", "~/.local/share/osint-pinboard")).expanduser()


def _token(root: Path) -> str:
    token_file = root / "api_token"
    if not token_file.exists():
        try:
            fd = os.open(token_file, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600)
            with os.fdopen(fd, "w", encoding="utf-8") as handle:
                handle.write(secrets.token_urlsafe(32))
        except FileExistsError:
            pass
    return token_file.read_text(encoding="utf-8").strip()


def _nearest_model_candidate(place: dict[str, Any], model_places: list[dict[str, Any]]) -> dict[str, Any]:
    nearest = min(model_places, key=lambda candidate: distance_km(
        (place["latitude"], place["longitude"]),
        (candidate["latitude"], candidate["longitude"])))
    return {"location_id": nearest["id"], "distance_km": round(distance_km(
        (place["latitude"], place["longitude"]),
        (nearest["latitude"], nearest["longitude"])), 3)}


class Pinboard:
    def __init__(self, data_dir: Path | None = None):
        self.store = Store(data_dir or default_data_dir())
        self.api_token = _token(self.store.root)

    def close(self) -> None:
        self.store.close()

    def capabilities(self) -> dict[str, Any]:
        return {"version": __version__, "data_dir": str(self.store.root),
                "exiftool": bool(shutil.which("exiftool")),
                "tesseract": bool(shutil.which("tesseract")),
                "geoclip": geoclip_available(),
                "plonk_research": plonk_available(),
                "vision": vision_available()}

    def add_entity(self, case_id: str, kind: str, value: str, label: str | None = None,
                   source_url: str | None = None) -> dict[str, Any]:
        canonical, normalized = normalize(kind, value)
        entity = self.store.upsert_entity(case_id, kind, canonical, normalized, label)
        self.store.add_observation(case_id, entity["id"], "manual", "Added by investigator", source_url)
        return entity

    def lookup(self, case_id: str, value: str, kind: str | None = None,
               sources: list[str] | None = None) -> dict[str, Any]:
        kind = kind or detect(value)
        if kind not in {"domain", "ip", "email", "username", "person"}:
            raise ValueError("Lookup supports domain, ip, email, username and person")
        canonical, normalized = normalize(kind, value)
        names = sources if sources is not None else [name for name, (kinds, _) in PROVIDERS.items() if kind in kinds]
        if not names or any(name not in PROVIDERS or kind not in PROVIDERS[name][0] for name in names):
            raise ValueError("Unknown or inapplicable source")
        subject = self.store.upsert_entity(case_id, kind, canonical, normalized)
        results: dict[str, dict[str, Any]] = {}

        def run(name: str) -> tuple[LookupResult, str]:
            started = now()
            try:
                result = PROVIDERS[name][1](canonical)
            except Exception as exc:
                result = LookupResult(name, "error", f"{type(exc).__name__}: {exc}")
            return result, started

        with ThreadPoolExecutor(max_workers=min(4, len(names))) as pool:
            future_names = {pool.submit(run, name): name for name in names}
            for future in as_completed(future_names):
                name = future_names[future]
                result, started = future.result()
                saved = 0
                if result.status == "ok":
                    for finding in result.findings:
                        try:
                            found_value, found_normalized = normalize(finding.type, finding.value)
                            entity = self.store.upsert_entity(case_id, finding.type, found_value,
                                                              found_normalized, finding.label)
                            self.store.add_observation(case_id, entity["id"], finding.source,
                                                       finding.claim, finding.source_url, finding.data)
                            if entity["id"] != subject["id"]:
                                self.store.add_link(case_id, subject["id"], entity["id"], finding.relation)
                            saved += 1
                        except (ValueError, KeyError):
                            continue
                self.store.add_run(case_id, subject["id"], name, result.status,
                                   f"{result.message}; {saved} saved", started)
                results[name] = {"status": result.status, "message": result.message, "saved": saved}
        return {"subject": subject, "sources": {name: results[name] for name in names}}

    def scan_social_posts(self, case_id: str, handle: str, query_term: str,
                          limit: int = 50) -> dict[str, Any]:
        self.store.require_case(case_id)
        started = now()
        try:
            result = scan_bluesky_author(handle, query_term, limit)
        except Exception as exc:
            self.store.add_run(case_id, None, "bluesky_posts", "error",
                               f"{type(exc).__name__}: {exc}", started)
            raise
        persisted = [self.store.add_social_suggestion(case_id, item) for item in result["suggestions"]]
        saved = [item for item, _ in persisted]
        added = sum(is_new for _, is_new in persisted)
        status = "ok" if saved else "empty"
        self.store.add_run(case_id, None, "bluesky_posts", status,
                           f"{result['fetched']} feed items fetched; {result['scanned']} authored posts checked; {len(saved)} phrase matches; {added} new", started)
        return {"handle": result["handle"], "fetched": result["fetched"], "scanned": result["scanned"],
                "saved": added, "matched": len(saved), "suggestions": saved}

    def add_photo(self, case_id: str, filename: str, data: bytes) -> dict[str, Any]:
        self.store.require_case(case_id)
        if not data or len(data) > MAX_PHOTO_BYTES:
            raise ValueError(f"Photo must be 1–{MAX_PHOTO_BYTES // (1024 * 1024)} MB")
        mime, ext = image_type(data)
        digest = hashlib.sha256(data).hexdigest()
        existing = self.store.find_photo(case_id, digest)
        if existing:
            return existing
        safe_name = Path(filename).name[:255] or "photo" + ext
        stored_name = secrets.token_hex(16) + ext
        path = self.store.uploads / stored_name
        fd = os.open(path, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600)
        photo: dict[str, Any] | None = None
        try:
            with os.fdopen(fd, "wb") as handle:
                handle.write(data)
            validate_photo(path, mime)
            analysis = analyze_photo(path)
            entity = self.store.upsert_entity(case_id, "photo", digest, digest,
                                              safe_name, {"mime": mime, "sha256": digest})
            photo = self.store.add_photo(case_id, entity["id"], safe_name, stored_name, mime,
                                         len(data), digest, analysis.metadata,
                                         analysis.ocr_text, analysis.ocr_status)
            self.store.add_observation(case_id, entity["id"], "local_file",
                                       "Photo imported", None,
                                       {"sha256": digest, "original_name": safe_name, "size": len(data)})
            if analysis.metadata:
                self.store.add_observation(case_id, entity["id"], "metadata",
                                           "Embedded photo metadata", None, analysis.metadata)
            if analysis.ocr_text:
                self.store.add_observation(case_id, entity["id"], "tesseract",
                                           "Text detected in photo", None,
                                           {"text": analysis.ocr_text, "status": analysis.ocr_status})
            if analysis.gps:
                self.store.add_location(photo["id"], *analysis.gps, method="exif",
                                        label="Embedded GPS", evidence={"source": "image metadata"})
            return photo
        except BaseException:
            if photo is not None:
                self.store.delete_photo(photo["id"])
            path.unlink(missing_ok=True)
            raise

    def predict_photo(self, photo_id: str) -> dict[str, Any]:
        photo = self.store.get_photo(photo_id)
        if not photo:
            raise KeyError("Photo not found")
        started = now()
        try:
            points = predict_locations(self.photo_path(photo_id))
        except Exception as exc:
            self.store.add_run(photo["case_id"], photo["entity_id"], "geoclip", "error",
                               f"{type(exc).__name__}: {exc}", started)
            raise
        locations = []
        batch_id = secrets.token_hex(12)
        for rank, point in enumerate(points[:5], 1):
            score = point.get("score")
            locations.append(self.store.add_location(
                photo_id, float(point["latitude"]), float(point["longitude"]),
                method="geoclip", label="GeoCLIP candidate",
                score=score if score is not None and 0 <= score <= 1 else None,
                evidence={"model": "GeoCLIP", "model_version": point.get("model_version", "unknown"),
                          "prediction_batch_id": batch_id, "rank": rank,
                          "photo_sha256": photo["sha256"], "raw_score": score,
                          "note": "Ranking signal, not verified probability"},
            ))
        status = "ok" if locations else "empty"
        run = self.store.add_run(photo["case_id"], photo["entity_id"], "geoclip", status,
                                 f"{len(locations)} candidates; batch={batch_id}", started)
        self._refresh_unreviewed_place_distances(photo_id)
        return {"photo_id": photo_id, "status": status, "run_id": run["id"],
                "locations": locations}

    def _refresh_unreviewed_place_distances(self, photo_id: str) -> None:
        photo = self.store.get_photo(photo_id)
        snapshot = self.store.snapshot(photo["case_id"])
        comparison = next(item for item in compare_photo_locations(snapshot)
                          if item["photo_id"] == photo_id)
        current_ids = {item["location_id"] for item in comparison["candidates"]
                       if "GeoCLIP" in item["source_types"] or "PLONK" in item["source_types"]}
        model_places = [place for place in snapshot["locations"] if place["id"] in current_ids]
        for clue in snapshot["locations"]:
            if (clue["photo_id"] != photo_id or clue["method"] not in {"ocr_wikipedia", "visual_wikipedia"}
                    or clue["review_status"] != "unreviewed"):
                continue
            evidence = dict(clue["evidence"])
            if model_places:
                evidence["nearest_model_candidate"] = _nearest_model_candidate(clue, model_places)
            else:
                evidence.pop("nearest_model_candidate", None)
            if evidence != clue["evidence"]:
                self.store.update_location_evidence(clue["id"], evidence)

    def predict_plonk_photo(self, photo_id: str) -> dict[str, Any]:
        """Opt-in PLONK research lead; never confirms a camera position."""
        photo = self.store.get_photo(photo_id)
        if not photo:
            raise KeyError("Photo not found")
        started = now()
        seed = seed_for_photo_sha256(photo["sha256"])
        try:
            result = predict_plonk_locations(self.photo_path(photo_id), seed)
            validate_plonk_result(result, seed)
            locations = []
            batch_id = secrets.token_hex(12)
            for rank, point in enumerate(result["candidates"][:5], 1):
                locations.append(self.store.add_location(
                    photo_id, float(point["latitude"]), float(point["longitude"]),
                    method="plonk", label="PLONK research candidate", evidence={
                        "model": result["model"], "model_revision": result["model_revision"],
                        "model_weight_sha256": result["model_weight_sha256"],
                        "encoder": result["encoder"], "encoder_revision": result["encoder_revision"],
                        "encoder_weight_sha256": result["encoder_weight_sha256"],
                        "prediction_batch_id": batch_id, "rank": rank,
                        "photo_sha256": photo["sha256"], "seed": seed,
                        "sample_support": point["sample_support"],
                        "sample_index": point["sample_index"],
                        "raw_samples": result["samples"],
                        "sample_count": result["sample_count"], "steps": result["steps"],
                        "cfg": result["cfg"], "diff_plonk_version": result["diff_plonk_version"],
                        "ranking_rule": result["ranking_rule"],
                        "note": "Unverified model lead; sample density is not a location probability. StreetCLIP weights: CC BY-NC 4.0.",
                    }))
        except Exception as exc:
            self.store.add_run(photo["case_id"], photo["entity_id"], "plonk", "error",
                               f"{type(exc).__name__}: {exc}", started)
            raise
        status = "ok" if locations else "empty"
        run = self.store.add_run(photo["case_id"], photo["entity_id"], "plonk", status,
                                 f"{len(locations)} research candidates; batch={batch_id}", started)
        self._refresh_unreviewed_place_distances(photo_id)
        return {"photo_id": photo_id, "status": status, "run_id": run["id"],
                "locations": locations}

    def reanalyze_photo(self, photo_id: str) -> dict[str, Any]:
        photo = self.store.get_photo(photo_id)
        if not photo:
            raise KeyError("Photo not found")
        started = now()
        analysis = analyze_photo(self.photo_path(photo_id))
        metadata = {**photo["metadata"], **analysis.metadata}
        ocr_text = analysis.ocr_text or photo["ocr_text"]
        ocr_status = analysis.ocr_status if analysis.ocr_text or not photo["ocr_text"] else photo["ocr_status"]
        updated = self.store.update_photo_analysis(photo_id, metadata, ocr_text, ocr_status)
        if metadata != photo["metadata"]:
            self.store.add_observation(photo["case_id"], photo["entity_id"], "metadata",
                                       "Photo metadata reanalyzed", None, analysis.metadata)
        if analysis.ocr_text and analysis.ocr_text != photo["ocr_text"]:
            self.store.add_observation(photo["case_id"], photo["entity_id"], "tesseract",
                                       "Text detected on reanalysis", None,
                                       {"text": analysis.ocr_text, "status": analysis.ocr_status})
        existing_exif = any(location["photo_id"] == photo_id and location["method"] == "exif"
                            for location in self.store.snapshot(photo["case_id"])["locations"])
        if analysis.gps and not existing_exif:
            self.store.add_location(photo_id, *analysis.gps, method="exif",
                                    label="Embedded GPS", evidence={"source": "image metadata"})
        status = "error" if analysis.ocr_status.startswith("error") else "ok"
        self.store.add_run(photo["case_id"], photo["entity_id"], "photo_analysis", status,
                           f"OCR: {analysis.ocr_status}; GPS: {bool(analysis.gps)}; "
                           f"previous OCR retained: {bool(photo['ocr_text'] and not analysis.ocr_text)}", started)
        return updated

    def inspect_photo(self, photo_id: str) -> dict[str, Any]:
        photo = self.store.get_photo(photo_id)
        if not photo:
            raise KeyError("Photo not found")
        started = now()
        try:
            result = inspect_visual(self.photo_path(photo_id))
            clues = []
            for item in result["clues"][:100]:
                if (not isinstance(item, dict) or not isinstance(item.get("kind"), str)
                        or not isinstance(item.get("label"), str)
                        or not isinstance(item.get("evidence"), dict)):
                    raise RuntimeError("Florence-2 returned invalid clue")
                try:
                    clues.append(self.store.add_visual_clue(
                        photo_id, item["kind"], item["label"], item.get("bbox"), item["evidence"]))
                except (ValueError, TypeError) as exc:
                    raise RuntimeError("Florence-2 returned invalid clue") from exc
        except Exception as exc:
            self.store.add_run(photo["case_id"], photo["entity_id"], "florence2", "error",
                               f"{type(exc).__name__}: {exc}", started)
            raise
        status = "ok" if clues else "empty"
        self.store.add_run(photo["case_id"], photo["entity_id"], "florence2", status,
                           f"{len(clues)} visual clues", started)
        return {"photo_id": photo_id, "status": status, "model": result.get("model"),
                "visual_clues": clues}

    def photo_search_phrases(self, photo_id: str) -> list[dict[str, Any]]:
        photo = self.store.get_photo(photo_id)
        if not photo:
            raise KeyError("Photo not found")
        case_snapshot = self.store.snapshot(photo["case_id"])
        visual_clues = [clue for clue in case_snapshot["visual_clues"]
                        if clue["photo_id"] == photo_id and clue["review_status"] != "rejected"]
        visual_names: list[tuple[str, str, str | None]] = []
        for clue in visual_clues:
            name = named_visual_phrase(clue["kind"], clue["label"])
            if name:
                visual_names.append((name, "visual_name", clue["id"]))
        photo_ocr = [(phrase, "photo_ocr", None) for phrase in ocr_phrases(photo["ocr_text"])]
        visual_ocr: list[tuple[str, str, str | None]] = []
        for clue in visual_clues:
            if clue["kind"] in {"sign_text", "text"}:
                visual_ocr.extend((phrase, "visual_ocr", clue["id"])
                                  for phrase in ocr_phrases(clue["label"]))
        groups = (photo_ocr, visual_names, visual_ocr)
        seen: set[str] = set()
        candidates = []
        for group in groups:
            for phrase, source, clue_id in group:
                key = phrase.casefold()
                if key not in seen:
                    seen.add(key)
                    candidates.append({"phrase": phrase, "source": source, "visual_clue_id": clue_id})
        return candidates[:30]

    def search_photo_clues(self, photo_id: str,
                           requested_phrases: list[str] | None = None) -> dict[str, Any]:
        photo = self.store.get_photo(photo_id)
        if not photo:
            raise KeyError("Photo not found")
        started = now()
        case_snapshot = self.store.snapshot(photo["case_id"])
        candidates = self.photo_search_phrases(photo_id)
        if requested_phrases is not None:
            if not 1 <= len(requested_phrases) <= 5 or len({p.casefold() for p in requested_phrases}) != len(requested_phrases):
                raise ValueError("Select one to five distinct extracted phrases")
            available = {item["phrase"]: item for item in candidates}
            if any(phrase not in available for phrase in requested_phrases):
                raise ValueError("Selected phrase is no longer present in this photo")
            selected = [(phrase, available[phrase]["source"], available[phrase]["visual_clue_id"])
                        for phrase in requested_phrases]
        else:
            groups = tuple([item for item in candidates if item["source"] == source]
                           for source in ("photo_ocr", "visual_name", "visual_ocr"))
            selected = []
            seen_phrases: set[str] = set()

            def include(item: dict[str, Any]) -> None:
                key = item["phrase"].casefold()
                if key not in seen_phrases and len(selected) < 5:
                    seen_phrases.add(key)
                    selected.append((item["phrase"], item["source"], item["visual_clue_id"]))

            for group in groups:
                if group:
                    include(group[0])
            for group in groups:
                for item in group:
                    include(item)
        phrases = [phrase for phrase, _, _ in selected]
        previous = [place for place in case_snapshot["locations"]
                    if place["photo_id"] == photo_id]
        comparison = next(item for item in compare_photo_locations(case_snapshot)
                          if item["photo_id"] == photo_id)
        current_model_ids = {item["location_id"] for item in comparison["candidates"]
                             if "GeoCLIP" in item["source_types"] or "PLONK" in item["source_types"]}
        model_places = [place for place in previous if place["id"] in current_model_ids]
        seen = {place["evidence"].get("source_url") for place in previous
                if place["method"] in {"ocr_wikipedia", "visual_wikipedia"}}
        locations: list[dict[str, Any]] = []
        errors: list[str] = []
        for phrase, source, clue_id in selected:
            try:
                places = search_wikipedia_places(phrase)
            except Exception as exc:
                errors.append(f"{phrase}: {type(exc).__name__}: {exc}")
                continue
            for place in places:
                if place["source_url"] in seen:
                    continue
                seen.add(place["source_url"])
                evidence: dict[str, Any] = {
                    "query_phrase": place["query_phrase"], "phrase_source": source,
                    "title_similarity": place["title_similarity"],
                    "source_url": place["source_url"], "query_url": place["query_url"],
                    "note": "Article coordinate is a named-place clue, not proof of camera position",
                }
                if source == "visual_name":
                    evidence["visual_clue_id"] = clue_id
                else:
                    evidence["ocr_phrase"] = place["query_phrase"]
                    if clue_id:
                        evidence["visual_clue_id"] = clue_id
                if model_places:
                    evidence["nearest_model_candidate"] = _nearest_model_candidate(place, model_places)
                locations.append(self.store.add_location(
                    photo_id, place["latitude"], place["longitude"],
                    "visual_wikipedia" if source == "visual_name" else "ocr_wikipedia",
                    label=place["title"], evidence=evidence,
                ))
        status = "ok" if locations else "error" if errors and len(errors) == len(phrases) else "empty"
        self.store.add_run(photo["case_id"], photo["entity_id"], "wikipedia_places", status,
                           f"{len(phrases)} clue phrases; {len(locations)} places; {len(errors)} errors", started)
        return {"photo_id": photo_id, "status": status, "phrases": phrases,
                "locations": locations, "errors": errors}

    def photo_path(self, photo_id: str) -> Path:
        photo = self.store.get_photo(photo_id)
        if not photo:
            raise KeyError("Photo not found")
        name = photo["stored_name"]
        if not re.fullmatch(r"[a-f0-9]{32}\.(jpg|png|webp|tif|heic)", name):
            raise ValueError("Invalid stored photo name")
        path = self.store.uploads / name
        if not path.is_file():
            raise FileNotFoundError("Photo file missing")
        return path

    def delete_photo(self, photo_id: str) -> None:
        name = self.store.delete_photo(photo_id)
        (self.store.uploads / name).unlink(missing_ok=True)

    def delete_case(self, case_id: str) -> None:
        names = self.store.delete_case(case_id)
        for name in names:
            (self.store.uploads / name).unlink(missing_ok=True)

    def snapshot(self, case_id: str) -> dict[str, Any]:
        snapshot = self.store.snapshot(case_id)
        return {"schema_version": 5, "exported_at": now(), **snapshot,
                "location_comparisons": compare_photo_locations(snapshot)}

    def export_bundle(self, case_id: str, destination: Path) -> Path:
        snapshot = self.snapshot(case_id)
        def write(path: Path) -> None:
            with ZipFile(path, "w", compression=ZIP_DEFLATED) as archive:
                archive.writestr("manifest.json", json.dumps(snapshot, ensure_ascii=False, indent=2))
                for photo in snapshot["photos"]:
                    archive.write(self.photo_path(photo["id"]), f"photos/{photo['stored_name']}")
            with ZipFile(path) as archive:
                if archive.testzip() is not None:
                    raise RuntimeError("Export ZIP integrity check failed")
                if set(archive.namelist()) != {"manifest.json"} | {
                        f"photos/{photo['stored_name']}" for photo in snapshot["photos"]}:
                    raise RuntimeError("Export ZIP content check failed")
                for photo in snapshot["photos"]:
                    if hashlib.sha256(archive.read(f"photos/{photo['stored_name']}")).hexdigest() != photo["sha256"]:
                        raise RuntimeError("Export photo checksum failed")
        return atomic_file(destination, write)
