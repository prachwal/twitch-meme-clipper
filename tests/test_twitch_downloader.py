from pathlib import Path

import pytest

from twitch_meme_clipper.media.twitch_downloader import (
    build_chat_download_command,
    build_media_download_command,
    build_trimmed_media_download_command,
    extract_progress_percent,
    parse_twitch_vod_id,
)


def test_parse_twitch_vod_id() -> None:
    assert parse_twitch_vod_id("1234567890") == "1234567890"
    assert parse_twitch_vod_id("https://www.twitch.tv/videos/1234567890") == "1234567890"
    assert parse_twitch_vod_id("https://m.twitch.tv/videos/987654321?t=01h2m3s") == "987654321"
    assert parse_twitch_vod_id("  https://twitch.tv/videos/555555/  ") == "555555"

    with pytest.raises(ValueError):
        parse_twitch_vod_id("not-an-id")
    with pytest.raises(ValueError):
        parse_twitch_vod_id("https://www.twitch.tv/streamer")


def test_build_chat_download_command() -> None:
    out = Path("chat.json")
    cmd = build_chat_download_command("123456", out, "TwitchDownloaderCLI")
    assert cmd[1:] == [
        "chatdownload",
        "--id",
        "123456",
        "-o",
        str(out),
        "-E",
        "--collision",
        "Overwrite",
    ]

    with pytest.raises(ValueError):
        build_chat_download_command("abc", out)


def test_build_media_download_command() -> None:
    out = Path("video.mp4")
    cmd = build_media_download_command("123456", out, "TwitchDownloaderCLI")
    assert cmd[1:] == [
        "videodownload",
        "--id",
        "123456",
        "-o",
        str(out),
        "--collision",
        "Overwrite",
    ]

    with pytest.raises(ValueError):
        build_media_download_command("abc", out)


def test_build_trimmed_media_download_command() -> None:
    out = Path("trimmed.mp4")
    cmd = build_trimmed_media_download_command("123456", out, 10000, 25500, "TwitchDownloaderCLI")
    assert cmd[1:] == [
        "videodownload",
        "--id",
        "123456",
        "--beginning",
        "10s",
        "--ending",
        "26s",
        "--trim-mode",
        "Exact",
        "-o",
        str(out),
        "--collision",
        "Overwrite",
    ]

    with pytest.raises(ValueError):
        build_trimmed_media_download_command("abc", out, 1000, 2000)
    with pytest.raises(ValueError):
        build_trimmed_media_download_command("123456", out, 2000, 1000)


def test_extract_progress_percent() -> None:
    assert extract_progress_percent("Downloading 42%") == 42
    assert extract_progress_percent("100%") == 100
    assert extract_progress_percent("no percent here") is None
    assert extract_progress_percent("Progress: 0%") == 0
    assert extract_progress_percent("150%") == 100
