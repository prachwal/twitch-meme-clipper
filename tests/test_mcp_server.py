import json
from pathlib import Path

from twitch_meme_clipper.chat.peak_detector import (
    detect_peaks_from_chat_file,
    extract_correlated_chat,
)
from twitch_meme_clipper.mcp.server import (
    add_clip,
    create_vod_project,
    delete_clip,
    detect_chat_peaks,
    export_clip,
    get_project_info,
    update_clip,
)
from twitch_meme_clipper.storage.project_io import load_project, save_project


def test_project_crud(tmp_path: Path):
    projects_dir = tmp_path / "projects"
    res = create_vod_project("123456789", projects_dir=str(projects_dir))
    assert "project_path" in res
    proj_path = res["project_path"]

    info = get_project_info(proj_path)
    assert info["vod_id"] == "123456789"

    # Add clip
    clip_res = add_clip(proj_path, title="Funny Moment", start_ms=1000, end_ms=15000, notes="lol")
    assert clip_res["title"] == "Funny Moment"
    clip_id = clip_res["id"]

    info = get_project_info(proj_path)
    assert len(info["clips"]) == 1

    # Update clip
    up_res = update_clip(proj_path, clip_id, title="Very Funny Moment", status="approved")
    assert up_res["title"] == "Very Funny Moment"
    assert up_res["status"] == "approved"

    # Delete clip
    del_res = delete_clip(proj_path, clip_id)
    assert del_res["deleted"] is True

    info = get_project_info(proj_path)
    assert len(info["clips"]) == 0


def test_chat_peak_detection(tmp_path: Path):
    chat_file = tmp_path / "chat.json"
    comments = []
    # Create some mock chat messages around 5000ms offset
    for i in range(10):
        comments.append({
            "content_offset_seconds": 5.0 + (i * 0.1),
            "commenter": {"_id": f"user{i}"},
            "message": {"body": "KEKW LUL 😂"},
        })
    # Add background noise
    for i in range(20):
        comments.append({
            "content_offset_seconds": 100.0 + i,
            "commenter": {"_id": f"noise{i}"},
            "message": {"body": "hello"},
        })

    chat_file.write_text(json.dumps({"comments": comments}), encoding="utf-8")

    peaks = detect_peaks_from_chat_file(chat_file, window_sec=5, min_unique_users=3)
    assert len(peaks) > 0
    p = peaks[0]
    assert p.message_count >= 10
    assert p.unique_users >= 3
    assert p.laugh_hits > 0


def test_extract_correlated_chat(tmp_path: Path):
    chat_file = tmp_path / "chat.json"
    comments = [
        {
            "content_offset_seconds": 10.0,
            "commenter": {"_id": "user1"},
            "message": {"body": "!lurk"},
        },
        {
            "content_offset_seconds": 11.5,
            "commenter": {"_id": "user2"},
            "message": {"body": "User gifted a tier 1 sub!"},
        },
        {
            "content_offset_seconds": 12.0,
            "commenter": {"_id": "user3"},
            "message": {"body": "KEKW LMAO"},
        },
        {
            "content_offset_seconds": 50.0,
            "commenter": {"_id": "user4"},
            "message": {"body": "unrelated message"},
        },
    ]
    chat_file.write_text(json.dumps({"comments": comments}), encoding="utf-8")

    res = extract_correlated_chat(chat_file, start_ms=10000, end_ms=15000, pre_ms=2000, post_ms=2000)
    assert res["total_messages"] == 3
    assert res["unique_users"] == 3
    assert res["laugh_hits"] == 1
    assert res["alert_or_bot_hits"] == 2
    assert len(res["messages"]) == 3
    # Verify anonymization (no username field in message dicts)
    for m in res["messages"]:
        assert "user" not in m
        assert "text" in m
        assert "offset_ms" in m


def test_mcp_detect_peaks_and_export(tmp_path: Path, monkeypatch):
    projects_dir = tmp_path / "projects"
    res = create_vod_project("987654321", projects_dir=str(projects_dir))
    proj_path = res["project_path"]

    # Write chat file
    chat_file = Path(proj_path).parent / "chat.json"
    comments = [
        {
            "content_offset_seconds": 10.0 + (i * 0.1),
            "commenter": {"_id": f"u{i}"},
            "message": {"body": "OMEGALUL"},
        }
        for i in range(5)
    ]
    chat_file.write_text(json.dumps({"comments": comments}), encoding="utf-8")

    # Update project with chat_path and mock media_path
    project = load_project(Path(proj_path))
    project.chat_path = str(chat_file.resolve())
    dummy_media = tmp_path / "dummy.mp4"
    dummy_media.write_bytes(b"fake media content")
    project.source_media_path = str(dummy_media.resolve())
    save_project(project, Path(proj_path))

    # Test MCP detect chat peaks
    peaks_res = detect_chat_peaks(proj_path)
    assert len(peaks_res["peaks"]) > 0

    # Add clip
    clip_res = add_clip(proj_path, title="Peak Clip", start_ms=0, end_ms=10000)
    clip_id = clip_res["id"]

    # Mock cut_clip
    def mock_cut(input_path, output_path, start_ms, end_ms, accurate=False, ffmpeg_bin="ffmpeg"):
        out = Path(output_path)
        out.parent.mkdir(parents=True, exist_ok=True)
        out.write_bytes(b"cut video content")
        return out

    monkeypatch.setattr("twitch_meme_clipper.mcp.server.cut_clip", mock_cut)

    export_res = export_clip(proj_path, clip_id)
    assert export_res["clip_id"] == clip_id
    assert Path(export_res["export_path"]).exists()
