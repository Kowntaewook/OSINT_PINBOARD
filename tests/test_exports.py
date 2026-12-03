import io
import json
from pathlib import Path
from zipfile import ZipFile

import pytest
from PIL import Image

from osint_pinboard.atomic import atomic_text
from osint_pinboard.service import Pinboard


def jpeg() -> bytes:
    image = Image.new("RGB", (64, 64), "#333333")
    buffer = io.BytesIO()
    image.save(buffer, format="JPEG")
    return buffer.getvalue()


def test_failed_bundle_export_preserves_existing_file(tmp_path, monkeypatch):
    board = Pinboard(tmp_path / "data")
    try:
        case = board.store.create_case("Export failure")
        photo = board.add_photo(case["id"], "evidence.jpg", jpeg())
        destination = tmp_path / "case.zip"
        destination.write_bytes(b"previous export")
        monkeypatch.setattr(board, "photo_path", lambda photo_id: (_ for _ in ()).throw(FileNotFoundError("missing")))
        with pytest.raises(FileNotFoundError):
            board.export_bundle(case["id"], destination)
        assert destination.read_bytes() == b"previous export"
        assert list(tmp_path.glob(".case.zip.*.tmp")) == []
        monkeypatch.undo()
        board.export_bundle(case["id"], destination)
        with ZipFile(destination) as archive:
            assert archive.testzip() is None
            assert json.loads(archive.read("manifest.json"))["photos"][0]["id"] == photo["id"]
    finally:
        board.close()


def test_failed_atomic_json_replace_preserves_previous_file(tmp_path, monkeypatch):
    destination = tmp_path / "case.json"
    destination.write_text("previous", encoding="utf-8")
    def fail_replace(source: Path, target: Path) -> None:
        raise OSError("disk error")
    monkeypatch.setattr("osint_pinboard.atomic.os.replace", fail_replace)
    with pytest.raises(OSError, match="disk error"):
        atomic_text(destination, '{"case": "new"}')
    assert destination.read_text(encoding="utf-8") == "previous"
    assert list(tmp_path.glob(".case.json.*.tmp")) == []
