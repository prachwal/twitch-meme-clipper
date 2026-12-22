import json
import logging
import subprocess
from pathlib import Path

from twitch_meme_clipper.models import MediaInfo

logger = logging.getLogger(__name__)


def probe_media(file_path: Path, ffprobe_bin: str = "ffprobe") -> MediaInfo:
    logger.info("Probing media file: %s (ffprobe=%s)", file_path, ffprobe_bin)
    cmd = [
        ffprobe_bin,
        "-v",
        "quiet",
        "-print_format",
        "json",
        "-show_format",
        "-show_streams",
        str(file_path),
    ]
    try:
        result = subprocess.run(
            cmd,
            capture_output=True,
            text=True,
            encoding="utf-8",
            errors="replace",
            check=True,
            timeout=30,
        )
    except Exception:
        logger.exception("Failed to probe media file: %s", file_path)
        raise

    data = json.loads(result.stdout)

    format_info = data.get("format", {})
    duration_str = format_info.get("duration", "0")
    try:
        duration_ms = int(float(duration_str) * 1000)
    except (ValueError, TypeError):
        duration_ms = 0

    streams = data.get("streams", [])
    has_video = False
    has_audio = False
    width = None
    height = None
    fps = None
    codec_video = None
    codec_audio = None

    for stream in streams:
        codec_type = stream.get("codec_type")
        if codec_type == "video" and not has_video:
            has_video = True
            width = stream.get("width")
            height = stream.get("height")
            codec_video = stream.get("codec_name")
            r_frame_rate = stream.get("r_frame_rate")
            if r_frame_rate and "/" in r_frame_rate:
                try:
                    num, den = r_frame_rate.split("/")
                    num_f, den_f = float(num), float(den)
                    if den_f > 0:
                        fps = round(num_f / den_f, 2)
                except (ValueError, ZeroDivisionError):
                    fps = None
        elif codec_type == "audio" and not has_audio:
            has_audio = True
            codec_audio = stream.get("codec_name")

    media_info = MediaInfo(
        path=str(file_path),
        duration_ms=duration_ms,
        has_video=has_video,
        has_audio=has_audio,
        width=width,
        height=height,
        fps=fps,
        codec_video=codec_video,
        codec_audio=codec_audio,
    )
    logger.debug("Successfully probed media: %s", media_info)
    return media_info
