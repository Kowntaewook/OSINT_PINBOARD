"""Consistent local workspace backup and restore to a new data directory."""

from __future__ import annotations

import hashlib
import json
import os
import re
import shutil
import sqlite3
import tempfile
from pathlib import Path
from zipfile import ZIP_DEFLATED, ZipFile

from . import __version__
from .atomic import atomic_file
from .db import DB_SCHEMA_VERSION, Store, now
from .photos import MAX_PHOTO_BYTES
from .videos import MAX_VIDEO_BYTES


BACKUP_FORMAT = 1
STORED_NAME = re.compile(r"[a-f0-9]{32}\.(jpg|png|webp|tif|heic)\Z")
VIDEO_STORED_NAME = re.compile(r"[a-f0-9]{32}\.(mp4|mov|webm)\Z")
MAX_BACKUP_BYTES = 10 * 1024 ** 3


def _hash_file(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as handle:
        for chunk in iter(lambda: handle.read(1024 * 1024), b""):
            digest.update(chunk)
    return digest.hexdigest()


def _hash_archive_member(archive: ZipFile, name: str) -> str:
    digest = hashlib.sha256()
    with archive.open(name) as handle:
        for chunk in iter(lambda: handle.read(1024 * 1024), b""):
            digest.update(chunk)
    return digest.hexdigest()


def _snapshot_database(source: sqlite3.Connection, destination: Path) -> None:
    with sqlite3.connect(destination) as copy:
        source.backup(copy)


def backup_workspace(store: Store, destination: Path) -> Path:
    """Archive a consistent SQLite snapshot and every DB-referenced media file."""
    def write(path: Path) -> None:
        with store.lock, tempfile.TemporaryDirectory(dir=store.root) as temporary:
            database = Path(temporary) / "database.sqlite3"
            _snapshot_database(store.conn, database)
            with sqlite3.connect(database) as frozen:
                frozen.row_factory = sqlite3.Row
                photos = [dict(row) for row in frozen.execute(
                    "SELECT stored_name, sha256, size FROM photos ORDER BY stored_name")]
                videos = [dict(row) for row in frozen.execute(
                    "SELECT stored_name, sha256, size FROM videos ORDER BY stored_name")]
            if len({photo["stored_name"] for photo in photos}) != len(photos):
                raise RuntimeError("Duplicate stored photo name")
            for photo in photos:
                if not STORED_NAME.fullmatch(photo["stored_name"]):
                    raise RuntimeError("Invalid stored photo name")
                source = store.uploads / photo["stored_name"]
                if source.stat().st_size != photo["size"] or _hash_file(source) != photo["sha256"]:
                    raise RuntimeError(f"Photo checksum differs: {photo['stored_name']}")
            for video in videos:
                if not VIDEO_STORED_NAME.fullmatch(video["stored_name"]):
                    raise RuntimeError("Invalid stored video name")
                source = store.uploads / video["stored_name"]
                if source.stat().st_size != video["size"] or _hash_file(source) != video["sha256"]:
                    raise RuntimeError(f"Video checksum differs: {video['stored_name']}")
            if database.stat().st_size + sum(item["size"] for item in photos + videos) > MAX_BACKUP_BYTES:
                raise ValueError("Workspace exceeds backup size limit")
            manifest = {"format": BACKUP_FORMAT, "created_at": now(),
                        "app_version": __version__, "db_schema_version": DB_SCHEMA_VERSION,
                        "database": {"size": database.stat().st_size, "sha256": _hash_file(database)},
                        "photos": photos, "videos": videos}
            with ZipFile(path, "w", compression=ZIP_DEFLATED) as archive:
                archive.writestr("backup-manifest.json", json.dumps(manifest, indent=2))
                archive.write(database, "database.sqlite3")
                for photo in photos:
                    archive.write(store.uploads / photo["stored_name"], f"photos/{photo['stored_name']}")
                for video in videos:
                    archive.write(store.uploads / video["stored_name"], f"videos/{video['stored_name']}")
        with ZipFile(path) as archive:
            if archive.testzip() is not None:
                raise RuntimeError("Backup ZIP integrity check failed")
            expected = {"backup-manifest.json", "database.sqlite3"} | {
                f"photos/{photo['stored_name']}" for photo in photos} | {
                f"videos/{video['stored_name']}" for video in videos}
            if set(archive.namelist()) != expected or len(archive.namelist()) != len(expected):
                raise RuntimeError("Backup content check failed")
            if _hash_archive_member(archive, "database.sqlite3") != manifest["database"]["sha256"]:
                raise RuntimeError("Backup database checksum failed")
            for photo in photos:
                if _hash_archive_member(archive, f"photos/{photo['stored_name']}") != photo["sha256"]:
                    raise RuntimeError(f"Backup photo checksum failed: {photo['stored_name']}")
            for video in videos:
                if _hash_archive_member(archive, f"videos/{video['stored_name']}") != video["sha256"]:
                    raise RuntimeError(f"Backup video checksum failed: {video['stored_name']}")
    return atomic_file(destination, write)


def _copy_verified(archive: ZipFile, member: str, destination: Path, expected: dict,
                   maximum: int) -> None:
    info = archive.getinfo(member)
    if info.file_size != expected["size"] or info.file_size > maximum:
        raise ValueError(f"Invalid backup member size: {member}")
    digest = hashlib.sha256()
    size = 0
    with archive.open(info) as source, destination.open("xb") as target:
        for chunk in iter(lambda: source.read(1024 * 1024), b""):
            size += len(chunk)
            if size > maximum:
                raise ValueError(f"Backup member exceeds limit: {member}")
            target.write(chunk)
            digest.update(chunk)
    if size != expected["size"] or digest.hexdigest() != expected["sha256"]:
        raise ValueError(f"Backup checksum differs: {member}")
    destination.chmod(0o600)


def restore_workspace(archive_path: Path, target: Path) -> Path:
    """Verify a backup completely before placing it at a previously unused path."""
    target = Path(target).expanduser().resolve()
    if target.exists():
        raise FileExistsError(f"Restore target already exists: {target}")
    target.parent.mkdir(parents=True, exist_ok=True)
    stage = Path(tempfile.mkdtemp(prefix=f".{target.name}.restore-", dir=target.parent))
    try:
        with ZipFile(archive_path) as archive:
            names = archive.namelist()
            if len(names) != len(set(names)) or "backup-manifest.json" not in names:
                raise ValueError("Invalid backup members")
            if archive.getinfo("backup-manifest.json").file_size > 1024 * 1024:
                raise ValueError("Backup manifest too large")
            manifest = json.loads(archive.read("backup-manifest.json"))
            if not isinstance(manifest, dict) or not isinstance(manifest.get("database"), dict):
                raise ValueError("Invalid backup manifest")
            if manifest.get("format") != BACKUP_FORMAT:
                raise ValueError("Unsupported backup format")
            if manifest.get("db_schema_version", 0) > DB_SCHEMA_VERSION:
                raise ValueError("Backup database is newer than this application")
            photos = manifest["photos"]
            if (not isinstance(photos, list) or not all(isinstance(p, dict) and
                    isinstance(p.get("stored_name"), str) and isinstance(p.get("size"), int) and
                    isinstance(p.get("sha256"), str) for p in photos)):
                raise ValueError("Invalid backup photo list")
            videos = manifest.get("videos", [])
            if (not isinstance(videos, list) or not all(isinstance(v, dict) and
                    isinstance(v.get("stored_name"), str) and isinstance(v.get("size"), int) and
                    isinstance(v.get("sha256"), str) for v in videos)):
                raise ValueError("Invalid backup video list")
            if len({p["stored_name"] for p in photos}) != len(photos):
                raise ValueError("Invalid backup photo list")
            if len({v["stored_name"] for v in videos}) != len(videos):
                raise ValueError("Invalid backup video list")
            if (not isinstance(manifest["database"].get("size"), int) or
                    not isinstance(manifest["database"].get("sha256"), str)):
                raise ValueError("Invalid backup database record")
            expected = {"backup-manifest.json", "database.sqlite3"} | {
                f"photos/{p['stored_name']}" for p in photos if STORED_NAME.fullmatch(p["stored_name"])} | {
                f"videos/{v['stored_name']}" for v in videos if VIDEO_STORED_NAME.fullmatch(v["stored_name"])}
            if set(names) != expected or len(expected) != len(photos) + len(videos) + 2:
                raise ValueError("Unexpected backup members")
            total = manifest["database"]["size"] + sum(item["size"] for item in photos + videos)
            if total > MAX_BACKUP_BYTES:
                raise ValueError("Backup exceeds size limit")
            _copy_verified(archive, "database.sqlite3", stage / "pinboard.sqlite3",
                           manifest["database"], MAX_BACKUP_BYTES)
            uploads = stage / "uploads"
            uploads.mkdir(mode=0o700)
            for photo in photos:
                _copy_verified(archive, f"photos/{photo['stored_name']}",
                               uploads / photo["stored_name"], photo, MAX_PHOTO_BYTES)
            for video in videos:
                _copy_verified(archive, f"videos/{video['stored_name']}",
                               uploads / video["stored_name"], video, MAX_VIDEO_BYTES)
        with sqlite3.connect(f"file:{stage / 'pinboard.sqlite3'}?mode=ro", uri=True) as db:
            if db.execute("PRAGMA integrity_check").fetchone()[0] != "ok":
                raise ValueError("Backup database integrity check failed")
            actual = sorted(db.execute("SELECT stored_name, sha256, size FROM photos"))
            listed = sorted((p["stored_name"], p["sha256"], p["size"]) for p in photos)
            if actual != listed:
                raise ValueError("Backup photos differ from database")
            has_videos = db.execute("SELECT 1 FROM sqlite_master WHERE type='table' AND name='videos'").fetchone()
            actual_videos = sorted(db.execute("SELECT stored_name, sha256, size FROM videos")) if has_videos else []
            listed_videos = sorted((v["stored_name"], v["sha256"], v["size"]) for v in videos)
            if actual_videos != listed_videos:
                raise ValueError("Backup videos differ from database")
            if db.execute("PRAGMA user_version").fetchone()[0] > DB_SCHEMA_VERSION:
                raise ValueError("Backup database is newer than this application")
        if target.exists():
            raise FileExistsError(f"Restore target already exists: {target}")
        os.replace(stage, target)
        return target
    finally:
        if stage.exists():
            shutil.rmtree(stage)
