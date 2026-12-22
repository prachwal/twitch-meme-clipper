from pathlib import Path

from twitch_meme_clipper.models import ClipProject, ClipSegment, MediaInfo
from twitch_meme_clipper.storage.project_io import load_project, save_project


def test_project_io_roundtrip(tmp_path: Path):
    proj_file = tmp_path / "test_project.json"

    mi = MediaInfo(path="source.mp4", duration_ms=60000, width=1920, height=1080, fps=60.0)
    seg = ClipSegment(title="Funny moment", start_ms=5000, end_ms=15000, punchline_ms=10000)
    
    project = ClipProject(
        schema_version="1.0",
        source_media_path="source.mp4",
        media_info=mi,
        clips=[seg],
    )

    save_project(project, proj_file)
    assert proj_file.exists()

    loaded = load_project(proj_file)
    assert loaded.schema_version == project.schema_version
    assert loaded.source_media_path == project.source_media_path
    assert loaded.media_info.duration_ms == mi.duration_ms
    assert len(loaded.clips) == 1
    assert loaded.clips[0].id == seg.id
    assert loaded.clips[0].title == seg.title
    assert loaded.clips[0].start_ms == seg.start_ms
    assert loaded.clips[0].end_ms == seg.end_ms
    assert loaded.clips[0].punchline_ms == seg.punchline_ms
    assert loaded.clips[0].duration_ms == 10000
    assert loaded.clips[0].is_twitch_valid is True
