import pytest
from pydantic import ValidationError

from twitch_meme_clipper.models import ClipProject, ClipSegment, MediaInfo


def test_clip_segment_duration_and_twitch_valid():
    # Valid twitch duration (e.g., 10 seconds = 10000 ms)
    seg = ClipSegment(start_ms=1000, end_ms=11000)
    assert seg.duration_ms == 10000
    assert seg.is_twitch_valid is True

    # Too short (< 5000 ms)
    seg_short = ClipSegment(start_ms=1000, end_ms=4000)
    assert seg_short.duration_ms == 3000
    assert seg_short.is_twitch_valid is False

    # Too long (> 60000 ms)
    seg_long = ClipSegment(start_ms=0, end_ms=65000)
    assert seg_long.duration_ms == 65000
    assert seg_long.is_twitch_valid is False


def test_clip_segment_validation_error():
    with pytest.raises(ValidationError):
        ClipSegment(start_ms=5000, end_ms=5000)

    with pytest.raises(ValidationError):
        ClipSegment(start_ms=5000, end_ms=4000)


def test_clip_project_structure():
    mi = MediaInfo(path="test.mp4", duration_ms=100000)
    proj = ClipProject(source_media_path="test.mp4", media_info=mi)
    assert proj.schema_version == "1.0"
    assert len(proj.clips) == 0
