import io
import json
import sqlite3
from pathlib import Path
from zipfile import ZipFile

import pytest
from PIL import Image

from osint_pinboard.backups import backup_workspace, restore_workspace
from osint_pinboard import backups
from osint_pinboard.cli import main
from osint_pinboard.service import Pinboard


def jpeg() -> bytes:
    image = Image.new("RGB", (80, 60), "#505050")
    buffer = io.BytesIO()
    image.save(buffer, format="JPEG")
    return buffer.getvalue()


def test_workspace_backup_restores_case_photo_and_new_token(tmp_path):
    source = Pinboard(tmp_path / "source")
    case = source.store.create_case("Restore me", "Source note")
    photo = source.add_photo(case["id"], "camera.jpg", jpeg())
    source.store.add_location(photo["id"], 37.5, 127, "manual", label="Candidate")
    original_token = source.api_token
    archive = tmp_path / "backup.zip"
    backup_workspace(source.store, archive)
    source.close()

    target = tmp_path / "restored"
    restore_workspace(archive, target)
    restored = Pinboard(target)
    try:
        snapshot = restored.snapshot(case["id"])
        assert snapshot["case"]["notes"] == "Source note"
        assert snapshot["locations"][0]["label"] == "Candidate"
        assert restored.photo_path(photo["id"]).read_bytes() == jpeg()
        assert restored.api_token != original_token
    finally:
        restored.close()
    with pytest.raises(FileExistsError):
        restore_workspace(archive, target)


def test_bad_backup_checksum_does_not_create_restore_target(tmp_path):
    board = Pinboard(tmp_path / "source")
    case = board.store.create_case("Checksum")
    board.add_photo(case["id"], "camera.jpg", jpeg())
    archive = tmp_path / "backup.zip"
    backup_workspace(board.store, archive)
    board.close()

    bad = tmp_path / "bad.zip"
    with ZipFile(archive) as original, ZipFile(bad, "w") as changed:
        for name in original.namelist():
            data = original.read(name)
            if name == "backup-manifest.json":
                manifest = json.loads(data)
                manifest["database"]["sha256"] = "0" * 64
                data = json.dumps(manifest).encode()
            changed.writestr(name, data)
    target = tmp_path / "restored"
    with pytest.raises(ValueError, match="checksum differs"):
        restore_workspace(bad, target)
    assert not target.exists()
    assert list(tmp_path.glob(".restored.restore-*")) == []


def test_backup_photo_list_uses_frozen_database_if_another_store_adds_photo(tmp_path, monkeypatch):
    root = tmp_path / "source"
    first = Pinboard(root)
    second = Pinboard(root)
    case = first.store.create_case("Concurrent addition")
    old = first.add_photo(case["id"], "old.jpg", jpeg())
    original_snapshot = backups._snapshot_database

    def snapshot_then_add(connection, destination):
        original_snapshot(connection, destination)
        image = Image.new("RGB", (81, 60), "#606060")
        buffer = io.BytesIO()
        image.save(buffer, format="JPEG")
        second.add_photo(case["id"], "new.jpg", buffer.getvalue())

    monkeypatch.setattr(backups, "_snapshot_database", snapshot_then_add)
    archive = tmp_path / "backup.zip"
    try:
        backup_workspace(first.store, archive)
    finally:
        first.close()
        second.close()
    target = tmp_path / "restored"
    restore_workspace(archive, target)
    restored = Pinboard(target)
    try:
        photos = restored.snapshot(case["id"])["photos"]
        assert [photo["id"] for photo in photos] == [old["id"]]
    finally:
        restored.close()


def test_backup_rejects_size_exceeding_restore_limit(tmp_path, monkeypatch):
    board = Pinboard(tmp_path / "source")
    case = board.store.create_case("Size limit")
    board.add_photo(case["id"], "camera.jpg", jpeg())
    archive = tmp_path / "backup.zip"
    archive.write_bytes(b"previous backup")
    monkeypatch.setattr(backups, "MAX_BACKUP_BYTES", 100)
    try:
        with pytest.raises(ValueError, match="backup size limit"):
            backup_workspace(board.store, archive)
        assert archive.read_bytes() == b"previous backup"
    finally:
        board.close()


def test_backup_does_not_publish_photo_changed_during_zip_write(tmp_path, monkeypatch):
    board = Pinboard(tmp_path / "source")
    case = board.store.create_case("Changed during backup")
    board.add_photo(case["id"], "camera.jpg", jpeg())
    archive = tmp_path / "backup.zip"
    archive.write_bytes(b"existing backup")
    original_write = ZipFile.write

    def change_photo_before_write(self, filename, arcname=None, *args, **kwargs):
        if arcname and arcname.startswith("photos/"):
            path = Path(filename)
            path.write_bytes(b"x" * path.stat().st_size)
        return original_write(self, filename, arcname, *args, **kwargs)

    monkeypatch.setattr(ZipFile, "write", change_photo_before_write)
    try:
        with pytest.raises(RuntimeError, match="Backup photo checksum failed"):
            backup_workspace(board.store, archive)
        assert archive.read_bytes() == b"existing backup"
    finally:
        board.close()


def test_restore_cli_reports_invalid_zip_without_traceback(tmp_path, capsys):
    invalid = tmp_path / "invalid.zip"
    invalid.write_bytes(b"not a ZIP")
    assert main(["restore", str(invalid), str(tmp_path / "restored")]) == 1
    assert "File is not a zip file" in capsys.readouterr().err
    assert not (tmp_path / "restored").exists()


def test_cli_reports_newer_database_schema_without_traceback(tmp_path, capsys):
    root = tmp_path / "newer"
    root.mkdir()
    with sqlite3.connect(root / "pinboard.sqlite3") as db:
        db.execute(f"PRAGMA user_version={backups.DB_SCHEMA_VERSION + 1}")
    assert main(["--data-dir", str(root), "capabilities"]) == 1
    assert "newer than this application" in capsys.readouterr().err
