import logging
import subprocess
from pathlib import Path

logger = logging.getLogger(__name__)


def build_cut_command(
    input_path: Path,
    output_path: Path,
    start_ms: int,
    end_ms: int,
    accurate: bool = False,
    ffmpeg_bin: str = "ffmpeg",
) -> list[str]:
    if not (0 <= start_ms < end_ms):
        raise ValueError("Invalid start_ms or end_ms range: 0 <= start_ms < end_ms is required.")

    start_s = f"{start_ms / 1000:.3f}"
    end_s = f"{end_ms / 1000:.3f}"
    dur_s = f"{(end_ms - start_ms) / 1000:.3f}"

    if not accurate:
        return [
            ffmpeg_bin,
            "-y",
            "-ss",
            start_s,
            "-to",
            end_s,
            "-i",
            str(input_path),
            "-c",
            "copy",
            "-avoid_negative_ts",
            "make_zero",
            str(output_path),
        ]
    else:
        return [
            ffmpeg_bin,
            "-y",
            "-ss",
            start_s,
            "-i",
            str(input_path),
            "-t",
            dur_s,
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
            str(output_path),
        ]


def cut_clip(
    input_path: Path,
    output_path: Path,
    start_ms: int,
    end_ms: int,
    accurate: bool = False,
    ffmpeg_bin: str = "ffmpeg",
) -> Path:
    logger.info(
        "Cutting clip from %s to %s (range: %dms - %dms, accurate=%s)",
        input_path,
        output_path,
        start_ms,
        end_ms,
        accurate,
    )
    output_path.parent.mkdir(parents=True, exist_ok=True)
    cmd = build_cut_command(input_path, output_path, start_ms, end_ms, accurate, ffmpeg_bin)
    try:
        res = subprocess.run(
            cmd,
            capture_output=True,
            text=True,
            encoding="utf-8",
            errors="replace",
            check=False,
        )
    except Exception:
        logger.exception("Failed to execute ffmpeg cut command: %s", cmd)
        raise

    if res.returncode != 0:
        err = res.stderr.strip() or res.stdout.strip()
        logger.error("FFmpeg cut failed with exit code %d: %s", res.returncode, err)
        raise RuntimeError(f"FFmpeg error: {err}")

    logger.info("Successfully cut clip to %s", output_path)
    return output_path
