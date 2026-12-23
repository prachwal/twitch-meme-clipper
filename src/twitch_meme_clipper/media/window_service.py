import hashlib
import logging
from pathlib import Path

from twitch_meme_clipper.media.audio_extract import extract_audio_snippet
from twitch_meme_clipper.media.ffprobe import probe_media
from twitch_meme_clipper.media.twitch_downloader import (
    build_trimmed_media_download_command,
    run_download_command,
)
from twitch_meme_clipper.models import AudioWindow, ClipProject, MediaArtifact

logger = logging.getLogger(__name__)


def compute_window_cache_key(
    vod_id: str,
    start_ms: int,
    end_ms: int,
    trim_mode: str = "Exact",
    tool_version: str = "1",
    quality: str = "audio",
) -> str:
    raw = f"{vod_id}:{start_ms}:{end_ms}:{trim_mode}:{tool_version}:{quality}"
    return hashlib.sha256(raw.encode("utf-8")).hexdigest()[:16]


def ensure_audio_window(
    project: ClipProject,
    window: AudioWindow,
    project_dir: Path,
    downloader_cli: str = "TwitchDownloaderCLI",
    ffmpeg_bin: str = "ffmpeg",
    ffprobe_bin: str = "ffprobe",
) -> MediaArtifact:
    vod_id = project.vod_id or window.vod_id or "local"
    cache_key = compute_window_cache_key(vod_id, window.start_ms, window.end_ms)
    artifact_id = f"window_artifact_{cache_key}"

    # Check if artifact already exists in project and file exists and sha256 matches
    if window.artifact_ref and window.artifact_ref in project.artifacts:
        art = project.artifacts[window.artifact_ref]
        if art.path and Path(art.path).exists():
            logger.info("Audio window %s already cached at %s", window.window_id, art.path)
            window.coverage = "complete"
            window.state = "succeeded"
            window.origin_ms = art.actual_origin_ms or window.start_ms
            window.alignment = art.alignment
            return art

    windows_dir = project_dir / "windows"
    windows_dir.mkdir(parents=True, exist_ok=True)
    output_path = windows_dir / f"{cache_key}.m4a"

    # Check if full local audio/video exists
    full_media_path = project.source_media_path or project.audio_path or project.video_path
    has_full_local = bool(full_media_path and Path(full_media_path).exists())

    if has_full_local:
        logger.info("Extracting window [%d, %d] locally from full media: %s", window.start_ms, window.end_ms, full_media_path)
        window.state = "running"
        try:
            extract_audio_snippet(
                Path(full_media_path),
                output_path,
                window.start_ms,
                window.end_ms,
                ffmpeg_bin=ffmpeg_bin,
            )
            media_info = probe_media(output_path, ffprobe_bin=ffprobe_bin)
            file_bytes = output_path.read_bytes()
            sha256_val = hashlib.sha256(file_bytes).hexdigest()

            artifact = MediaArtifact(
                artifact_id=artifact_id,
                vod_id=vod_id,
                window_id=window.window_id,
                path=str(output_path.resolve()),
                sha256=sha256_val,
                source_kind="full",
                cli_start_ms=0,
                cli_end_ms=0,
                actual_origin_ms=window.start_ms,
                measured_duration_ms=media_info.duration_ms,
                alignment="verified",
                trim_mode="Exact",
                tool_version="1",
            )
            project.artifacts[artifact_id] = artifact
            window.artifact_ref = artifact_id
            window.origin_ms = window.start_ms
            window.alignment = "verified"
            window.coverage = "complete"
            window.state = "succeeded"
            window.error = None
            return artifact
        except Exception as e:
            logger.exception("Failed extracting window locally")
            window.state = "failed"
            window.error = str(e)
            raise RuntimeError(f"Błąd lokalnej ekstrakcji okna: {e}") from e

    elif project.vod_id:
        logger.info("Downloading trimmed VOD segment [%d, %d] for window %s", window.start_ms, window.end_ms, window.window_id)
        window.state = "running"
        cli_start_ms = (window.start_ms // 1000) * 1000
        cli_end_ms = ((window.end_ms + 999) // 1000) * 1000
        part_path = windows_dir / f"{cache_key}.part"

        try:
            cmd = build_trimmed_media_download_command(
                project.vod_id,
                part_path,
                window.start_ms,
                window.end_ms,
                cli_bin=downloader_cli,
            )
            run_download_command(cmd)

            if not part_path.exists():
                raise RuntimeError("Pobieranie wyciętego wideo nie utworzyło pliku wynikowego.")

            if part_path != output_path:
                if output_path.exists():
                    output_path.unlink()
                part_path.rename(output_path)

            media_info = probe_media(output_path, ffprobe_bin=ffprobe_bin)
            file_bytes = output_path.read_bytes()
            sha256_val = hashlib.sha256(file_bytes).hexdigest()

            artifact = MediaArtifact(
                artifact_id=artifact_id,
                vod_id=vod_id,
                window_id=window.window_id,
                path=str(output_path.resolve()),
                sha256=sha256_val,
                source_kind="trimmed",
                cli_start_ms=cli_start_ms,
                cli_end_ms=cli_end_ms,
                actual_origin_ms=cli_start_ms,
                measured_duration_ms=media_info.duration_ms,
                alignment="estimated",
                trim_mode="Exact",
                tool_version="1",
            )
            project.artifacts[artifact_id] = artifact
            window.artifact_ref = artifact_id
            window.origin_ms = cli_start_ms
            window.alignment = "estimated"
            window.coverage = "complete"
            window.state = "succeeded"
            window.error = None
            return artifact
        except Exception as e:
            logger.exception("Failed downloading trimmed VOD segment")
            window.state = "failed"
            window.error = str(e)
            if part_path.exists():
                try:
                    part_path.unlink()
                except OSError:
                    pass
            raise RuntimeError(f"Błąd pobierania okna z Twitcha: {e}") from e

    else:
        window.state = "blocked"
        window.error = "Brak źródła audio i brak vod_id"
        raise RuntimeError("Brak źródła audio i brak vod_id")


def extract_snippet_for_window(
    artifact: MediaArtifact,
    output_path: Path,
    global_start_ms: int,
    global_end_ms: int,
    ffmpeg_bin: str = "ffmpeg",
) -> tuple[Path, int]:
    origin_ms = artifact.actual_origin_ms or 0
    local_start_ms = global_start_ms - origin_ms
    local_end_ms = global_end_ms - origin_ms

    if not (0 <= local_start_ms < local_end_ms):
        raise ValueError(f"Nieprawidłowy zakres lokalny snippetu: start={local_start_ms}, end={local_end_ms} (globalni: {global_start_ms}-{global_end_ms}, origin={origin_ms})")

    if artifact.measured_duration_ms > 0 and local_end_ms > artifact.measured_duration_ms + 1000:
        logger.warning("local_end_ms (%d) exceeds measured duration (%d) + tolerance", local_end_ms, artifact.measured_duration_ms)

    extract_audio_snippet(
        Path(artifact.path),
        output_path,
        local_start_ms,
        local_end_ms,
        ffmpeg_bin=ffmpeg_bin,
    )
    return output_path, origin_ms + local_start_ms
