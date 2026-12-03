"""Bounded local video inspection and reproducible frame sampling."""

from __future__ import annotations

import json
import math
import shutil
import subprocess
from pathlib import Path


MAX_VIDEO_BYTES = 100 * 1024 * 1024
MAX_VIDEO_SECONDS = 300
MAX_SAMPLE_FRAMES = 5


def video_type(data: bytes) -> tuple[str, str]:
    """Identify supported containers from bytes, not the supplied filename."""
    if len(data) >= 12 and data[4:8] == b"ftyp":
        return ("video/quicktime", ".mov") if data[8:12] == b"qt  " else ("video/mp4", ".mp4")
    if data.startswith(b"\x1a\x45\xdf\xa3") and b"webm" in data[:256].lower():
        return "video/webm", ".webm"
    raise ValueError("Unsupported video type (MP4, MOV, WebM)")


def inspect_video(path: Path) -> dict:
    if not shutil.which("ffprobe") or not shutil.which("ffmpeg"):
        raise RuntimeError("Install FFmpeg and ffprobe for video analysis")
    try:
        result = subprocess.run(
            ["ffprobe", "-v", "error", "-show_format", "-show_streams", "-of", "json", str(path)],
            capture_output=True, text=True, timeout=25, check=False,
        )
    except (OSError, subprocess.TimeoutExpired) as exc:
        raise ValueError(f"Video probe failed: {type(exc).__name__}") from exc
    if result.returncode or len(result.stdout) > 200_000:
        raise ValueError("Video could not be inspected")
    try:
        data = json.loads(result.stdout)
        streams = data["streams"]
        fmt = data["format"]
        video = next(stream for stream in streams if stream.get("codec_type") == "video")
        duration = float(fmt.get("duration") or video.get("duration"))
        width, height = int(video["width"]), int(video["height"])
    except (KeyError, StopIteration, ValueError, TypeError) as exc:
        raise ValueError("Video needs a readable video track and duration") from exc
    if not (math.isfinite(duration) and 0 < duration <= MAX_VIDEO_SECONDS):
        raise ValueError(f"Video duration must be at most {MAX_VIDEO_SECONDS} seconds")
    if not (0 < width <= 4096 and 0 < height <= 4096 and width * height <= 16_000_000):
        raise ValueError("Video resolution exceeds the supported limit")
    format_name = str(fmt.get("format_name") or "")
    if not any(name in format_name.split(",") for name in ("mov", "mp4", "webm", "matroska")):
        raise ValueError("Unsupported video container")
    tags = fmt.get("tags") if isinstance(fmt.get("tags"), dict) else {}
    stream_tags = video.get("tags") if isinstance(video.get("tags"), dict) else {}
    audio = next((stream for stream in streams if stream.get("codec_type") == "audio"), None)
    return {
        "duration_seconds": round(duration, 3), "width": width, "height": height,
        "video_codec": str(video.get("codec_name") or "unknown"),
        "audio_codec": str(audio.get("codec_name")) if audio else None,
        "container": format_name, "format_tags": tags, "video_tags": stream_tags,
    }


def frame_offsets(duration: float) -> list[float]:
    count = min(MAX_SAMPLE_FRAMES, max(1, int(duration)))
    return [round(duration * (index + 0.5) / count, 3) for index in range(count)]


def extract_frame(video_path: Path, offset_seconds: float, output_path: Path) -> None:
    """Decode one oriented frame at a bounded size; never interpolate a location."""
    try:
        result = subprocess.run(
            ["ffmpeg", "-nostdin", "-hide_banner", "-loglevel", "error", "-ss",
             f"{offset_seconds:.3f}", "-i", str(video_path), "-frames:v", "1", "-vf",
             "scale=w='min(iw,1600)':h='min(ih,1600)':force_original_aspect_ratio=decrease:force_divisible_by=2",
             "-q:v", "3", "-y", str(output_path)],
            capture_output=True, text=True, timeout=45, check=False,
        )
    except (OSError, subprocess.TimeoutExpired) as exc:
        raise ValueError(f"Video frame extraction failed: {type(exc).__name__}") from exc
    if result.returncode or not output_path.is_file() or output_path.stat().st_size == 0:
        raise ValueError("Video frame extraction failed")
