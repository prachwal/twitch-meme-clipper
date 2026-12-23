import logging
import subprocess
from pathlib import Path

logger = logging.getLogger(__name__)


def extract_audio_snippet(
    input_path: Path,
    output_path: Path,
    start_ms: int,
    end_ms: int,
    ffmpeg_bin: str = "ffmpeg",
) -> Path:
    """Extracts an audio snippet from a media file using ffmpeg.

    Validates 0 <= start_ms < end_ms, creates parent dirs, and runs ffmpeg
    to output mono 16kHz 64k audio.
    """
    logger.info(
        "Extracting audio snippet from %s -> %s (%dms - %dms)",
        input_path,
        output_path,
        start_ms,
        end_ms,
    )
    if start_ms < 0 or start_ms >= end_ms:
        raise ValueError(f"Invalid time range: start_ms={start_ms}, end_ms={end_ms}")

    output_path.parent.mkdir(parents=True, exist_ok=True)

    start_sec = start_ms / 1000.0
    duration_sec = (end_ms - start_ms) / 1000.0

    cmd = [
        ffmpeg_bin,
        "-y",
        "-ss",
        f"{start_sec:.3f}",
        "-i",
        str(input_path),
        "-t",
        f"{duration_sec:.3f}",
        "-vn",
        "-ac",
        "1",
        "-ar",
        "16000",
        "-b:a",
        "64k",
        str(output_path),
    ]

    try:
        result = subprocess.run(
            cmd,
            capture_output=True,
            text=True,
            encoding="utf-8",
            errors="replace",
            check=False,
        )
    except Exception:
        logger.exception("Failed to execute ffmpeg audio extraction: %s", cmd)
        raise

    if result.returncode != 0:
        err_msg = result.stderr.strip() or result.stdout.strip()
        logger.exception("FFmpeg audio extraction failed with code %d: %s", result.returncode, err_msg)
        raise RuntimeError(f"Błąd ekstrakcji audio: {err_msg}")

    logger.info("Successfully extracted audio snippet to %s", output_path)
    return output_path
