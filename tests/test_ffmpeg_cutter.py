from pathlib import Path

import pytest

from twitch_meme_clipper.media.ffmpeg_cutter import build_cut_command


def test_build_cut_command_invalid_range():
    with pytest.raises(ValueError):
        build_cut_command(Path("in.mp4"), Path("out.mp4"), start_ms=5000, end_ms=5000)

    with pytest.raises(ValueError):
        build_cut_command(Path("in.mp4"), Path("out.mp4"), start_ms=6000, end_ms=5000)


def test_build_cut_command_fast():
    cmd = build_cut_command(
        Path("in.mp4"), Path("out.mp4"), start_ms=1000, end_ms=11500, accurate=False, ffmpeg_bin="ffmpeg"
    )
    assert cmd == [
        "ffmpeg",
        "-y",
        "-ss",
        "1.000",
        "-to",
        "11.500",
        "-i",
        "in.mp4",
        "-c",
        "copy",
        "-avoid_negative_ts",
        "make_zero",
        "out.mp4",
    ]


def test_build_cut_command_accurate():
    cmd = build_cut_command(
        Path("in.mp4"), Path("out.mp4"), start_ms=500, end_ms=5500, accurate=True, ffmpeg_bin="ffmpeg"
    )
    assert cmd == [
        "ffmpeg",
        "-y",
        "-ss",
        "0.500",
        "-i",
        "in.mp4",
        "-t",
        "5.000",
        "-c:v",
        "libx264",
        "-preset",
        "veryfast",
        "-crf",
        "18",
        "-c:a",
        "aac",
        "-b:a",
        "192k",
        "-movflags",
        "+faststart",
        "out.mp4",
    ]
