from __future__ import annotations

import importlib.util
import json
import os
import shutil
import subprocess
import sys
from dataclasses import dataclass
from pathlib import Path
from typing import Any

from PIL import Image, ExifTags

MAX_PHOTO_BYTES = 20 * 1024 * 1024
MIME_EXT = {
    "image/jpeg": ".jpg",
    "image/png": ".png",
    "image/webp": ".webp",
    "image/tiff": ".tif",
    "image/heic": ".heic",
}


def image_type(data: bytes) -> tuple[str, str]:
    if data.startswith(b"\xff\xd8\xff"):
        mime = "image/jpeg"
    elif data.startswith(b"\x89PNG\r\n\x1a\n"):
        mime = "image/png"
    elif data[:4] in {b"II*\x00", b"MM\x00*"}:
        mime = "image/tiff"
    elif data.startswith(b"RIFF") and data[8:12] == b"WEBP":
        mime = "image/webp"
    elif data[4:8] == b"ftyp" and data[8:12] in {b"heic", b"heix", b"hevc", b"mif1"}:
        mime = "image/heic"
    else:
        raise ValueError("Unsupported image type (JPEG, PNG, WebP, TIFF, HEIC)")
    return mime, MIME_EXT[mime]


def validate_photo(path: Path, mime: str) -> None:
    """Reject damaged or oversized images before they enter the case database."""
    try:
        with Image.open(path) as image:
            if image.width * image.height > 50_000_000:
                raise ValueError("Photo exceeds 50 megapixels")
            image.verify()
    except (OSError, SyntaxError, Image.DecompressionBombError) as exc:
        if mime != "image/heic" or not shutil.which("exiftool"):
            raise ValueError("Photo data is not a readable image") from exc
        try:
            result = subprocess.run(["exiftool", "-s3", "-FileType", str(path)],
                                    capture_output=True, text=True, timeout=20, check=False)
        except (OSError, subprocess.TimeoutExpired) as error:
            raise ValueError("HEIC validation failed") from error
        if result.returncode != 0 or result.stdout.strip().upper() not in {"HEIC", "HEIF"}:
            raise ValueError("Photo data is not a readable HEIC image") from exc


@dataclass(frozen=True)
class PhotoAnalysis:
    metadata: dict[str, Any]
    gps: tuple[float, float] | None
    ocr_text: str
    ocr_status: str


def _number(value: Any) -> float | None:
    try:
        if hasattr(value, "numerator") and hasattr(value, "denominator"):
            return float(value.numerator) / float(value.denominator)
        return float(value)
    except (TypeError, ValueError, ZeroDivisionError):
        return None


def _coordinate(parts: Any, ref: Any, positive: str, negative: str) -> float | None:
    hemisphere = str(ref).upper()
    if hemisphere not in {positive, negative} or not isinstance(parts, (list, tuple)) or len(parts) != 3:
        return None
    values = [_number(part) for part in parts]
    if any(value is None for value in values):
        return None
    value = values[0] + values[1] / 60 + values[2] / 3600  # type: ignore[operator]
    return -value if hemisphere == negative else value


def _pillow_metadata(path: Path) -> tuple[dict[str, Any], tuple[float, float] | None]:
    try:
        with Image.open(path) as image:
            metadata: dict[str, Any] = {"format": image.format, "width": image.width, "height": image.height}
            exif = image.getexif()
            for tag_id, field in ((271, "make"), (272, "model"), (36867, "captured_at"), (274, "orientation")):
                value = exif.get(tag_id)
                if value is not None:
                    metadata[field] = str(value)
            gps_ifd = exif.get_ifd(34853)
            if gps_ifd:
                tags = {ExifTags.GPSTAGS.get(key, key): value for key, value in gps_ifd.items()}
                lat = _coordinate(tags.get("GPSLatitude"), tags.get("GPSLatitudeRef"), "N", "S")
                lon = _coordinate(tags.get("GPSLongitude"), tags.get("GPSLongitudeRef"), "E", "W")
                if lat is not None and lon is not None and -90 <= lat <= 90 and -180 <= lon <= 180:
                    metadata["gps_latitude"] = lat
                    metadata["gps_longitude"] = lon
                    return metadata, (lat, lon)
            return metadata, None
    except (OSError, ValueError, SyntaxError) as exc:
        return {"metadata_error": str(exc)}, None


def _exiftool_metadata(path: Path) -> tuple[dict[str, Any], tuple[float, float] | None] | None:
    if not shutil.which("exiftool"):
        return None
    command = ["exiftool", "-j", "-n", "-G1", "-s", "-GPSLatitude", "-GPSLongitude",
               "-GPSLatitudeRef", "-GPSLongitudeRef",
               "-DateTimeOriginal", "-CreateDate", "-Make", "-Model", "-ImageWidth",
               "-ImageHeight", "-Orientation", str(path)]
    try:
        result = subprocess.run(command, capture_output=True, text=True, timeout=20, check=False)
        if result.returncode != 0 or len(result.stdout) > 100_000:
            return None
        raw = json.loads(result.stdout)[0]
        metadata = {key: value for key, value in raw.items() if key != "SourceFile"}
        # EXIF GPS DMS values are unsigned; their Ref tags carry the hemisphere.
        # ExifTool also supplies a signed Composite pair when both refs exist.
        lat = _number(raw.get("Composite:GPSLatitude"))
        lon = _number(raw.get("Composite:GPSLongitude"))
        if lat is None or lon is None:
            lat, lon = None, None
            groups = {key.split(":", 1)[0] for key in raw if key.endswith(":GPSLatitude")}
            for group in ["GPS", *sorted(groups - {"GPS", "Composite"})]:
                pair_lat, pair_lon = (_number(raw.get(f"{group}:GPSLatitude")),
                                      _number(raw.get(f"{group}:GPSLongitude")))
                if pair_lat is None or pair_lon is None:
                    continue
                if group == "GPS":
                    lat_ref, lon_ref = (str(raw.get("GPS:GPSLatitudeRef", "")).upper(),
                                        str(raw.get("GPS:GPSLongitudeRef", "")).upper())
                    if lat_ref not in {"N", "S"} or lon_ref not in {"E", "W"}:
                        continue
                    pair_lat = -abs(pair_lat) if lat_ref == "S" else abs(pair_lat)
                    pair_lon = -abs(pair_lon) if lon_ref == "W" else abs(pair_lon)
                lat, lon = pair_lat, pair_lon
                break
        if lat is not None and lon is not None and -90 <= lat <= 90 and -180 <= lon <= 180:
            metadata["gps_latitude"] = lat
            metadata["gps_longitude"] = lon
            return metadata, (lat, lon)
        return metadata, None
    except (OSError, subprocess.TimeoutExpired, ValueError, IndexError, TypeError):
        return None


def _ocr(path: Path) -> tuple[str, str]:
    if not shutil.which("tesseract"):
        return "", "unavailable: install Tesseract to enable OCR"
    try:
        languages = subprocess.run(["tesseract", "--list-langs"], capture_output=True,
                                   text=True, timeout=10, check=False).stdout.splitlines()
        installed = {line.strip() for line in languages if line.strip() and " " not in line}
        requested = os.environ.get("OSINT_PINBOARD_OCR_LANG", "kor+eng").split("+")
        selected = [lang for lang in requested if lang in installed]
        if not selected:
            selected = ["eng"] if "eng" in installed else sorted(installed)[:1]
        if not selected:
            return "", "unavailable: no Tesseract language data"
        result = subprocess.run(["tesseract", str(path), "stdout", "-l", "+".join(selected),
                                 "--psm", "11"], capture_output=True, text=True, timeout=45, check=False)
        if result.returncode != 0:
            return "", f"error: {result.stderr.strip()[:300]}"
        return result.stdout.strip()[:12_000], "ok: " + "+".join(selected)
    except (OSError, subprocess.TimeoutExpired) as exc:
        return "", f"error: {exc}"


def analyze_photo(path: Path) -> PhotoAnalysis:
    fallback_meta, fallback_gps = _pillow_metadata(path)
    exiftool = _exiftool_metadata(path)
    if exiftool:
        metadata, gps = exiftool
        metadata = {**fallback_meta, **metadata}
        gps = gps or fallback_gps
    else:
        metadata, gps = fallback_meta, fallback_gps
    text, status = _ocr(path)
    return PhotoAnalysis(metadata, gps, text, status)


def geoclip_available() -> bool:
    python = os.environ.get("OSINT_PINBOARD_GEOCLIP_PYTHON")
    if python and Path(python).expanduser().absolute() != Path(sys.executable).absolute():
        try:
            result = subprocess.run(
                [python, "-c", "import importlib.util, sys; sys.exit(0 if "
                 "all(importlib.util.find_spec(name) for name in ('geoclip', 'osint_pinboard')) "
                 "else 1)"],
                capture_output=True, timeout=10, check=False,
            )
            return result.returncode == 0
        except (OSError, subprocess.TimeoutExpired):
            return False
    return importlib.util.find_spec("geoclip") is not None


def plonk_available() -> bool:
    """Check the interpreter and locally cached pinned weights before automatic work."""
    python = os.environ.get("OSINT_PINBOARD_PLONK_PYTHON", sys.executable)
    if python == sys.executable and importlib.util.find_spec("plonk") is None:
        return False
    try:
        result = subprocess.run(
            [python, "-c", "from osint_pinboard.plonk_model import check_pinned_cache; check_pinned_cache()"],
            capture_output=True, timeout=20, check=False)
        return result.returncode == 0
    except (OSError, subprocess.TimeoutExpired):
        return False


def predict_locations(path: Path) -> list[dict[str, float]]:
    """Run optional GeoCLIP in a child process so model failure cannot crash the API."""
    python = os.environ.get("OSINT_PINBOARD_GEOCLIP_PYTHON", sys.executable)
    try:
        result = subprocess.run([python, "-m", "osint_pinboard.geo_worker", str(path)],
                                capture_output=True, text=True, timeout=240, check=False)
    except subprocess.TimeoutExpired as exc:
        raise RuntimeError("GeoCLIP timed out after 240 seconds") from exc
    if result.returncode != 0:
        raise RuntimeError((result.stderr or result.stdout).strip()[-600:] or "GeoCLIP failed")
    try:
        data = json.loads(result.stdout.strip().splitlines()[-1])
    except (ValueError, IndexError) as exc:
        raise RuntimeError("GeoCLIP returned invalid JSON") from exc
    if "error" in data:
        raise RuntimeError(data["error"])
    candidates = data["candidates"]
    if not isinstance(candidates, list):
        raise RuntimeError("GeoCLIP returned invalid candidates")
    model_version = data.get("model_version")
    if isinstance(model_version, str):
        for candidate in candidates:
            if isinstance(candidate, dict):
                candidate["model_version"] = model_version
    return candidates


def predict_plonk_locations(path: Path, seed: int) -> dict[str, Any]:
    python = os.environ.get("OSINT_PINBOARD_PLONK_PYTHON", sys.executable)
    try:
        result = subprocess.run([python, "-m", "osint_pinboard.plonk_worker", str(path), str(seed)],
                                capture_output=True, text=True, timeout=240, check=False)
    except subprocess.TimeoutExpired as exc:
        raise RuntimeError("PLONK timed out after 240 seconds") from exc
    except OSError as exc:
        raise RuntimeError(f"PLONK Python could not start: {exc}") from exc
    if result.returncode != 0:
        raise RuntimeError((result.stderr or result.stdout).strip()[-600:] or "PLONK failed")
    try:
        data = json.loads(result.stdout.strip().splitlines()[-1])
    except (ValueError, IndexError) as exc:
        raise RuntimeError("PLONK returned invalid JSON") from exc
    if "error" in data:
        raise RuntimeError(data["error"])
    if not isinstance(data.get("candidates"), list) or not isinstance(data.get("samples"), list):
        raise RuntimeError("PLONK returned invalid candidates")
    return data
