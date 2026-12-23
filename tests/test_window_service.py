from pathlib import Path
from unittest.mock import patch

import pytest

from twitch_meme_clipper.media.window_service import (
    compute_window_cache_key,
    ensure_audio_window,
    extract_snippet_for_window,
)
from twitch_meme_clipper.models import AudioWindow, ClipProject, MediaArtifact, MediaInfo


def test_compute_window_cache_key():
    k1 = compute_window_cache_key("123", 1000, 5000)
    k2 = compute_window_cache_key("123", 1000, 5000)
    k3 = compute_window_cache_key("123", 1000, 6000)
    assert k1 == k2
    assert k1 != k3
    assert len(k1) == 16


def test_ensure_audio_window_cached(tmp_path):
    project = ClipProject(vod_id="12345")
    dummy_file = tmp_path / "cached_audio.m4a"
    dummy_file.write_bytes(b"mock audio data")

    artifact = MediaArtifact(
        artifact_id="art_1",
        vod_id="12345",
        window_id="win_1",
        path=str(dummy_file),
        sha256="abc",
        source_kind="trimmed",
        actual_origin_ms=10000,
        measured_duration_ms=30000,
        alignment="verified",
    )
    project.artifacts["art_1"] = artifact

    window = AudioWindow(
        window_id="win_1",
        vod_id="12345",
        start_ms=10000,
        end_ms=40000,
        artifact_ref="art_1",
    )

    res = ensure_audio_window(project, window, tmp_path)
    assert res.artifact_id == "art_1"
    assert window.state == "succeeded"


@patch("twitch_meme_clipper.media.window_service.extract_audio_snippet")
@patch("twitch_meme_clipper.media.window_service.probe_media")
def test_ensure_audio_window_local_full(mock_probe, mock_extract, tmp_path):
    full_media = tmp_path / "full.mp4"
    full_media.write_bytes(b"full media")

    mock_probe.return_value = MediaInfo(
        path=str(full_media),
        duration_ms=30000,
        has_video=True,
        has_audio=True,
    )

    def side_effect(src, out, *args, **kwargs):
        Path(out).parent.mkdir(parents=True, exist_ok=True)
        Path(out).write_bytes(b"extracted snippet")

    mock_extract.side_effect = side_effect

    project = ClipProject(
        vod_id="12345",
        source_media_path=str(full_media),
    )
    window = AudioWindow(
        window_id="win_1",
        vod_id="12345",
        start_ms=10000,
        end_ms=40000,
    )

    art = ensure_audio_window(project, window, tmp_path)
    assert art.source_kind == "full"
    assert window.state == "succeeded"
    assert window.origin_ms == 10000
    mock_extract.assert_called_once()


def test_ensure_audio_window_missing_source_raises(tmp_path):
    project = ClipProject(vod_id=None, source_media_path="")
    window = AudioWindow(
        window_id="win_1",
        vod_id="",
        start_ms=10000,
        end_ms=40000,
    )

    with pytest.raises(RuntimeError, match="Brak źródła audio"):
        ensure_audio_window(project, window, tmp_path)
    assert window.state == "blocked"


@patch("twitch_meme_clipper.media.window_service.extract_audio_snippet")
def test_extract_snippet_for_window(mock_extract, tmp_path):
    artifact_file = tmp_path / "trimmed_window.m4a"
    artifact_file.write_bytes(b"trimmed audio")

    artifact = MediaArtifact(
        artifact_id="art_1",
        vod_id="12345",
        path=str(artifact_file),
        actual_origin_ms=120000,
        measured_duration_ms=100000,
    )

    out_snippet = tmp_path / "snippet.mp3"
    global_start = 120550
    global_end = 205250

    _output_path, returned_origin_ms = extract_snippet_for_window(
        artifact, out_snippet, global_start, global_end
    )

    assert returned_origin_ms == 120550
    mock_extract.assert_called_once()
    args, _kwargs = mock_extract.call_args
    assert args[2] == 550
    assert args[3] == 85250
