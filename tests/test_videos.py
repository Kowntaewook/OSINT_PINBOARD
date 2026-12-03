"""Real FFmpeg video import, frame evidence, and archive round trips."""

import json
import shutil
import subprocess
from zipfile import ZipFile

import pytest
from fastapi.testclient import TestClient

from osint_pinboard.api import create_app
from osint_pinboard.backups import backup_workspace, restore_workspace
from osint_pinboard.service import Pinboard


pytestmark = pytest.mark.skipif(
    not shutil.which("ffmpeg") or not shutil.which("ffprobe"), reason="FFmpeg is required"
)


@pytest.fixture
def sample_video(tmp_path):
    path = tmp_path / "sample.mp4"
    subprocess.run([
        "ffmpeg", "-nostdin", "-loglevel", "error", "-f", "lavfi", "-i",
        "testsrc2=size=160x96:rate=2:duration=2", "-c:v", "mpeg4", "-y", str(path),
    ], check=True, timeout=20)
    return path.read_bytes()


def test_video_upload_frames_export_backup_and_delete(tmp_path, sample_video):
    app = create_app(tmp_path / "workspace")
    with TestClient(app) as client:
        client.headers["Authorization"] = f"Bearer {app.state.board.api_token}"
        case = client.post("/api/cases", json={"title": "Video case"}).json()
        case_id = case["id"]
        response = client.post(f"/api/cases/{case_id}/videos", files={
            "file": ("walkthrough.mp4", sample_video, "video/mp4")})
        assert response.status_code == 201, response.text
        video = response.json()
        assert video["metadata"]["duration_seconds"] == pytest.approx(2.0)
        assert video["metadata"]["width"] == 160
        assert client.get(f"/api/videos/{video['id']}/file", headers={"Authorization": ""}).status_code == 401
        assert client.get(f"/api/videos/{video['id']}/file").content == sample_video

        snapshot = client.get(f"/api/cases/{case_id}").json()
        assert len(snapshot["videos"]) == 1
        assert len(snapshot["video_frames"]) == 2
        assert len(snapshot["photos"]) == 2
        assert [frame["offset_seconds"] for frame in snapshot["video_frames"]] == [0.5, 1.5]
        for frame in snapshot["video_frames"]:
            photo_id = frame["photo_id"]
            assert client.get(f"/api/photos/{photo_id}/file").content.startswith(b"\xff\xd8")
            assert any(item["id"] == photo_id for item in snapshot["photos"])

        bundle = tmp_path / "case.zip"
        app.state.board.export_bundle(case_id, bundle)
        with ZipFile(bundle) as archive:
            assert f"videos/{video['stored_name']}" in archive.namelist()
            assert archive.read(f"videos/{video['stored_name']}") == sample_video
            assert len(json.loads(archive.read("manifest.json"))["video_frames"]) == 2

        backup = tmp_path / "workspace.zip"
        backup_workspace(app.state.board.store, backup)
        restore_workspace(backup, tmp_path / "restored")
        restored = Pinboard(tmp_path / "restored")
        try:
            assert restored.video_path(video["id"]).read_bytes() == sample_video
            assert len(restored.snapshot(case_id)["video_frames"]) == 2
        finally:
            restored.close()

        assert client.delete(f"/api/videos/{video['id']}").json()["sampled_frames_retained"] is True
        after = client.get(f"/api/cases/{case_id}").json()
        assert after["videos"] == []
        assert len(after["photos"]) == 2
        assert client.get(f"/api/videos/{video['id']}/file").status_code == 404


def test_video_rejects_unreadable_file(tmp_path):
    app = create_app(tmp_path / "workspace")
    with TestClient(app) as client:
        client.headers["Authorization"] = f"Bearer {app.state.board.api_token}"
        case_id = client.post("/api/cases", json={"title": "Invalid video"}).json()["id"]
        bad = client.post(f"/api/cases/{case_id}/videos", files={
            "file": ("bad.mp4", b"not a video", "video/mp4")})
        assert bad.status_code == 422
        assert client.get(f"/api/cases/{case_id}").json()["videos"] == []
