import json
from pathlib import Path

import httpx
import pytest
from typer.testing import CliRunner

from twitch_meme_clipper.chat.normalize import normalize_chat_file
from twitch_meme_clipper.cli import app
from twitch_meme_clipper.config import AppConfig
from twitch_meme_clipper.providers.twitch import (
    TwitchHelixClient,
    VodNotFoundError,
    parse_twitch_duration_ms,
)
from twitch_meme_clipper.storage.project_io import migrate_project_dict

runner = CliRunner()


def test_migration_1_0_to_1_1(tmp_path: Path):
    old_data = {
        "schema_version": "1.0",
        "source_media_path": "test.mp4",
        "clips": [
            {
                "id": "clip123",
                "title": "Test Clip",
                "start_ms": 1000,
                "end_ms": 10000,
                "status": "draft"
            }
        ]
    }
    migrated = migrate_project_dict(old_data)
    assert migrated["schema_version"] == "1.1"
    assert "audio_windows" in migrated
    assert "artifacts" in migrated
    assert migrated["clips"][0]["human_review"]["status"] == "pending"


def test_app_config_defaults():
    config = AppConfig()
    assert config.cloud_processing_allowed is False
    assert config.downloader_path == "TwitchDownloaderCLI"


def test_parse_twitch_duration_ms():
    assert parse_twitch_duration_ms("1h20m3s") == 4803000
    assert parse_twitch_duration_ms("45s") == 45000
    assert parse_twitch_duration_ms("2h") == 7200000
    with pytest.raises(ValueError):
        parse_twitch_duration_ms("invalid")
    with pytest.raises(ValueError):
        parse_twitch_duration_ms("")


def test_twitch_helix_client_get_video_metadata():
    def handler(request: httpx.Request) -> httpx.Response:
        if "id=12345" in str(request.url):
            return httpx.Response(
                200,
                json={
                    "data": [
                        {
                            "id": "12345",
                            "user_id": "999",
                            "user_login": "teststreamer",
                            "title": "Awesome Stream",
                            "duration": "1h10m",
                            "created_at": "2026-12-23T00:00:00Z",
                            "url": "https://twitch.tv/videos/12345",
                            "language": "en"
                        }
                    ]
                },
            )
        elif "id=notfound" in str(request.url):
            return httpx.Response(200, json={"data": []})
        elif "id=error401" in str(request.url):
            return httpx.Response(401, json={"error": "Unauthorized"})
        return httpx.Response(404)

    transport = httpx.MockTransport(handler)
    client = TwitchHelixClient(client_id="test_id", access_token="test_token", transport=transport)

    meta = client.get_video_metadata("12345")
    assert meta.id == "12345"
    assert meta.duration_ms == 4200000
    assert meta.user_login == "teststreamer"

    with pytest.raises(VodNotFoundError):
        client.get_video_metadata("notfound")

    with pytest.raises(httpx.HTTPStatusError):
        client.get_video_metadata("error401")


def test_normalize_chat_file(tmp_path: Path):
    raw_chat_data = {
        "comments": [
            {
                "_id": "msg1",
                "content_offset_seconds": 10.5,
                "commenter": {"id": "user1", "name": "alice"},
                "message": {"body": "Hello world!"}
            },
            {
                "_id": "msg2",
                "content_offset_seconds": -5,
                "commenter": {"id": "user2"},
                "message": {"body": "Bad offset"}
            },
            {
                "_id": "msg1",
                "content_offset_seconds": 11.0,
                "commenter": {"id": "user1"},
                "message": {"body": "Duplicate ID"}
            },
            {
                "_id": "msg3",
                "content_offset_seconds": 7000.0,
                "commenter": {"id": "user3"},
                "message": {"body": "Too late"}
            }
        ]
    }
    raw_path = tmp_path / "raw_chat.json"
    raw_path.write_text(json.dumps(raw_chat_data), encoding="utf-8")

    out_jsonl = tmp_path / "normalized.jsonl"
    result = normalize_chat_file(raw_path, out_jsonl, vod_duration_ms=6000000)

    assert result.total_raw == 4
    assert result.kept == 1
    assert result.rejected_invalid == 2
    assert result.deduplicated == 1
    assert result.coverage == "complete"

    empty_path = tmp_path / "empty_chat.json"
    empty_path.write_text(json.dumps({"comments": []}), encoding="utf-8")
    out_empty_jsonl = tmp_path / "empty_normalized.jsonl"
    empty_res = normalize_chat_file(empty_path, out_empty_jsonl)
    assert empty_res.coverage == "complete-empty"


def test_cli_doctor_json():
    result = runner.invoke(app, ["doctor", "--json"])
    assert result.exit_code == 0
    data = json.loads(result.stdout)
    assert "TwitchDownloaderCLI" in data
    assert "ffmpeg" in data
    assert "OPENROUTER_API_KEY" in data
    assert isinstance(data["OPENROUTER_API_KEY"], bool)
