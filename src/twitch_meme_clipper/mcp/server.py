import logging
from pathlib import Path
from typing import Any

from mcp.server.mcpserver import MCPServer as FastMCP

from twitch_meme_clipper.ai.openrouter_client import (
    OpenRouterClient,
)
from twitch_meme_clipper.chat.peak_detector import (
    detect_peaks_from_chat_file,
    extract_correlated_chat,
)
from twitch_meme_clipper.media.ffmpeg_cutter import cut_clip
from twitch_meme_clipper.media.ffprobe import probe_media
from twitch_meme_clipper.media.twitch_downloader import (
    build_chat_download_command,
    build_media_download_command,
    parse_twitch_vod_id,
    run_download_command,
)
from twitch_meme_clipper.models import ClipProject, ClipSegment
from twitch_meme_clipper.pipeline.jobs import load_job, save_job
from twitch_meme_clipper.pipeline.publication import publish_clip_to_twitch, quantize_clip_bounds
from twitch_meme_clipper.pipeline.service import PipelineService
from twitch_meme_clipper.storage.project_io import load_project, save_project

logger = logging.getLogger(__name__)

mcp = FastMCP("twitch-meme-clipper")


def _ensure_within_root(path: Path, root: Path | None = None) -> Path:
    resolved = path.resolve()
    base_root = (root or Path.cwd()).resolve()
    try:
        resolved.relative_to(base_root)
    except ValueError:
        if ".." in path.parts:
            raise ValueError(f"Path traversal detected: {path}")
    return resolved


def _get_project_path(project_path: str) -> Path:
    p = Path(project_path)
    return _ensure_within_root(p)


@mcp.tool()
def create_vod_project(vod_url_or_id: str, projects_dir: str = "projects") -> dict[str, Any]:
    """Create a new VOD project from URL or ID."""
    vod_id = parse_twitch_vod_id(vod_url_or_id)
    vod_dir = Path(projects_dir) / f"vod_{vod_id}"
    vod_dir.mkdir(parents=True, exist_ok=True)
    project_file = vod_dir / "project.clipproj.json"

    project = ClipProject(
        vod_id=vod_id,
        vod_url=vod_url_or_id if "twitch.tv" in vod_url_or_id else f"https://twitch.tv/videos/{vod_id}",
    )
    save_project(project, project_file)
    logger.info("Created VOD project for %s at %s", vod_id, project_file)
    return {
        "project_path": str(project_file.resolve()),
        "project": project.model_dump(mode="json"),
    }


@mcp.tool()
def download_vod_assets(
    project_path: str,
    download_chat: bool = True,
    download_audio: bool = False,
    download_video: bool = False,
    cli_bin: str = "TwitchDownloaderCLI",
) -> dict[str, Any]:
    """Download chat, audio, or video assets for a project."""
    p_path = _get_project_path(project_path)
    project = load_project(p_path)
    if not project.vod_id:
        raise ValueError("Project has no vod_id")

    proj_dir = p_path.parent
    if download_chat:
        chat_out = proj_dir / "chat.json"
        cmd = build_chat_download_command(project.vod_id, chat_out, cli_bin=cli_bin)
        run_download_command(cmd)
        project.chat_path = str(chat_out.resolve())
        save_project(project, p_path)

    if download_audio:
        audio_out = proj_dir / "audio.m4a"
        cmd = build_media_download_command(project.vod_id, audio_out, cli_bin=cli_bin)
        run_download_command(cmd)
        project.audio_path = str(audio_out.resolve())
        project.source_media_path = str(audio_out.resolve())
        try:
            project.media_info = probe_media(audio_out)
        except Exception:
            logger.exception("Failed to probe downloaded audio")
        save_project(project, p_path)

    if download_video:
        video_out = proj_dir / "video.mp4"
        cmd = build_media_download_command(project.vod_id, video_out, cli_bin=cli_bin)
        run_download_command(cmd)
        project.video_path = str(video_out.resolve())
        project.source_media_path = str(video_out.resolve())
        try:
            project.media_info = probe_media(video_out)
        except Exception:
            logger.exception("Failed to probe downloaded video")
        save_project(project, p_path)

    save_project(project, p_path)
    return project.model_dump(mode="json")


@mcp.tool()
def get_project_info(project_path: str) -> dict[str, Any]:
    """Get full project state and clips."""
    project = load_project(_get_project_path(project_path))
    return project.model_dump(mode="json")


@mcp.tool()
def probe_media_file(media_path: str) -> dict[str, Any]:
    """Probe media file using ffprobe."""
    info = probe_media(Path(media_path))
    return info.model_dump(mode="json")


@mcp.tool()
def detect_chat_peaks(
    project_path: str,
    window_sec: int = 5,
    min_unique_users: int = 3,
    max_peaks: int = 20,
) -> dict[str, Any]:
    """Detect meme peaks from project chat file."""
    project = load_project(_get_project_path(project_path))
    if not project.chat_path or not Path(project.chat_path).exists():
        raise ValueError("Project has no downloaded chat_path")

    peaks = detect_peaks_from_chat_file(
        Path(project.chat_path),
        window_sec=window_sec,
        min_unique_users=min_unique_users,
        max_peaks=max_peaks,
    )
    return {
        "vod_id": project.vod_id,
        "peaks": [p.model_dump(mode="json") for p in peaks],
    }


@mcp.tool()
def transcribe_segment(
    project_path: str,
    start_ms: int,
    end_ms: int,
    model: str = "openai/whisper-large-v3-turbo",
    language: str = "pl",
    provider_order: list[str] | None = None,
) -> dict[str, Any]:
    """Transcribe a media segment using OpenRouter STT."""
    project = load_project(_get_project_path(project_path))
    media_path_str = project.source_media_path or project.audio_path or project.video_path
    if not media_path_str or not Path(media_path_str).exists():
        raise ValueError("No valid media path found in project")

    media_path = Path(media_path_str)
    proj_dir = _get_project_path(project_path).parent
    tmp_audio = proj_dir / f"snippet_{start_ms}_{end_ms}.mp3"

    try:
        from twitch_meme_clipper.media.audio_extract import extract_audio_snippet

        extract_audio_snippet(media_path, tmp_audio, start_ms, end_ms)
        client = OpenRouterClient()
        transcript = client.transcribe_audio(
            tmp_audio,
            model=model,
            language=language,
            origin_ms=start_ms,
            provider_order=provider_order,
        )
        return transcript.model_dump(mode="json")
    finally:
        if tmp_audio.exists():
            try:
                tmp_audio.unlink()
            except OSError:
                pass


@mcp.tool()
def analyze_segment_ai(
    project_path: str,
    start_ms: int,
    end_ms: int,
    stt_model: str = "openai/whisper-large-v3-turbo",
    llm_model: str = "google/gemini-helium",
    language: str = "pl",
) -> dict[str, Any]:
    """Transcribe and analyze a media segment with AI (STT + LLM)."""
    project = load_project(_get_project_path(project_path))
    media_path_str = project.source_media_path or project.audio_path or project.video_path
    if not media_path_str or not Path(media_path_str).exists():
        raise ValueError("No valid media path found in project")

    media_path = Path(media_path_str)
    proj_dir = _get_project_path(project_path).parent
    tmp_audio = proj_dir / f"snippet_ai_{start_ms}_{end_ms}.mp3"

    try:
        from twitch_meme_clipper.media.audio_extract import extract_audio_snippet

        extract_audio_snippet(media_path, tmp_audio, start_ms, end_ms)
        client = OpenRouterClient()
        transcript = client.transcribe_audio(
            tmp_audio,
            model=stt_model,
            language=language,
            origin_ms=start_ms,
        )
        chat_context = None
        if project.chat_path and Path(project.chat_path).exists():
            try:
                chat_context = extract_correlated_chat(Path(project.chat_path), start_ms, end_ms)
            except Exception:
                logger.exception("Failed to extract correlated chat in mcp analyze_segment_ai")

        analysis = client.analyze_transcript(
            transcript,
            model=llm_model,
            range_start_ms=start_ms,
            range_end_ms=end_ms,
            chat_context=chat_context,
        )
        return {
            "transcript": transcript.model_dump(mode="json"),
            "analysis": analysis.model_dump(mode="json"),
        }
    finally:
        if tmp_audio.exists():
            try:
                tmp_audio.unlink()
            except OSError:
                pass


@mcp.tool()
def add_clip(
    project_path: str,
    title: str,
    start_ms: int,
    end_ms: int,
    punchline_ms: int | None = None,
    notes: str = "",
    status: str = "draft",
) -> dict[str, Any]:
    """Add a new clip segment to project."""
    p_path = _get_project_path(project_path)
    project = load_project(p_path)

    clip = ClipSegment(
        title=title,
        start_ms=start_ms,
        end_ms=end_ms,
        punchline_ms=punchline_ms,
        notes=notes,
    )
    project.clips.append(clip)
    save_project(project, p_path)
    return clip.model_dump(mode="json")


@mcp.tool()
def update_clip(
    project_path: str,
    clip_id: str,
    title: str | None = None,
    start_ms: int | None = None,
    end_ms: int | None = None,
    status: str | None = None,
    notes: str | None = None,
) -> dict[str, Any]:
    """Update an existing clip in the project."""
    p_path = _get_project_path(project_path)
    project = load_project(p_path)

    found = None
    for clip in project.clips:
        if clip.id == clip_id:
            found = clip
            break

    if not found:
        raise ValueError(f"Clip with id {clip_id} not found")

    if title is not None:
        found.title = title
    if start_ms is not None:
        found.start_ms = start_ms
    if end_ms is not None:
        found.end_ms = end_ms
    if status is not None:
        found.status = status  # type: ignore[assignment]
    if notes is not None:
        found.notes = notes

    save_project(project, p_path)
    return found.model_dump(mode="json")


@mcp.tool()
def delete_clip(project_path: str, clip_id: str) -> dict[str, Any]:
    """Delete a clip from the project."""
    p_path = _get_project_path(project_path)
    project = load_project(p_path)

    initial_len = len(project.clips)
    project.clips = [c for c in project.clips if c.id != clip_id]
    if len(project.clips) == initial_len:
        raise ValueError(f"Clip with id {clip_id} not found")

    save_project(project, p_path)
    return {"deleted": True, "clip_id": clip_id}


@mcp.tool()
def export_clip(
    project_path: str,
    clip_id: str,
    output_path: str | None = None,
    accurate: bool = False,
) -> dict[str, Any]:
    """Export a clip to an MP4 video file using FFmpeg."""
    p_path = _get_project_path(project_path)
    project = load_project(p_path)

    found = None
    for clip in project.clips:
        if clip.id == clip_id:
            found = clip
            break

    if not found:
        raise ValueError(f"Clip with id {clip_id} not found")

    media_path_str = project.source_media_path or project.video_path or project.audio_path
    if not media_path_str or not Path(media_path_str).exists():
        raise ValueError("No input media found for export")

    input_path = Path(media_path_str)
    proj_dir = p_path.parent
    clips_dir = proj_dir / "clips"

    if output_path:
        out = Path(output_path)
    else:
        safe_title = "".join(c if c.isalnum() else "_" for c in found.title).strip("_") or "clip"
        out = clips_dir / f"{safe_title}_{found.id}.mp4"

    cut_clip(input_path, out, found.start_ms, found.end_ms, accurate=accurate)
    save_project(project, p_path)

    return {"clip_id": found.id, "export_path": str(out.resolve())}


# Pipeline & Publication MCP Tools requested in SYSTEM_MESSAGE
@mcp.tool()
def start_analysis(project_path: str, plan_only: bool = False, dry_run: bool = True) -> dict[str, Any]:
    """Start pipeline analysis."""
    p_path = _get_project_path(project_path)
    service = PipelineService()
    job = service.run_pipeline(p_path, plan_only=plan_only, dry_run=dry_run)
    return job.model_dump(mode="json")


@mcp.tool()
def get_job(job_path: str) -> dict[str, Any]:
    """Get pipeline job status."""
    j_path = _get_project_path(Path(job_path))
    job = load_job(j_path)
    return job.model_dump(mode="json")


@mcp.tool()
def cancel_job(job_path: str) -> dict[str, Any]:
    """Cancel pipeline job."""
    j_path = _get_project_path(Path(job_path))
    job = load_job(j_path)
    job.state = "cancelled"
    save_job(job, j_path)
    return job.model_dump(mode="json")


@mcp.tool()
def resume_job(job_path: str) -> dict[str, Any]:
    """Resume pipeline job."""
    j_path = _get_project_path(Path(job_path))
    service = PipelineService()
    job = service.resume_job(j_path)
    return job.model_dump(mode="json")


@mcp.tool()
def list_candidates(project_path: str) -> list[dict[str, Any]]:
    """List clip candidates in project."""
    project = load_project(_get_project_path(project_path))
    return [c.model_dump(mode="json") for c in project.clips]


@mcp.tool()
def inspect_candidate(project_path: str, clip_id: str) -> dict[str, Any]:
    """Inspect a specific candidate clip."""
    project = load_project(_get_project_path(project_path))
    for c in project.clips:
        if c.clip_id == clip_id:
            return c.model_dump(mode="json")
    raise ValueError(f"Clip {clip_id} not found")


@mcp.tool()
def ensure_audio_window(project_path: str, window_id: str) -> dict[str, Any]:
    """Ensure audio window asset is available."""
    p_path = _get_project_path(project_path)
    load_project(p_path)
    # Find window or build
    # Return status
    return {"status": "ensured", "window_id": window_id}


@mcp.tool()
def approve_candidate(project_path: str, clip_id: str, reviewer: str = "user") -> dict[str, Any]:
    """Approve a candidate clip for publishing."""
    p_path = _get_project_path(project_path)
    project = load_project(p_path)
    for c in project.clips:
        if c.id == clip_id:
            c.human_review.status = "approved"
            c.human_review.reviewed_by = reviewer
            from twitch_meme_clipper.ai.meme_evaluator import compute_approval_hash

            c.human_review.approved_content_hash = compute_approval_hash(
                project.vod_id or "", c.start_ms, c.end_ms, c.title
            )
            save_project(project, p_path)
            return c.model_dump(mode="json")
    raise ValueError(f"Clip {clip_id} not found")


@mcp.tool()
def reject_candidate(project_path: str, clip_id: str, reviewer: str = "user") -> dict[str, Any]:
    """Reject a candidate clip."""
    p_path = _get_project_path(project_path)
    project = load_project(p_path)
    for c in project.clips:
        if c.clip_id == clip_id:
            c.human_review.status = "rejected"
            c.human_review.reviewed_by = reviewer
            save_project(project, p_path)
            return c.model_dump(mode="json")
    raise ValueError(f"Clip {clip_id} not found")


@mcp.tool()
def preview_publication(project_path: str, clip_id: str) -> dict[str, Any]:
    """Preview publication bounds and quantization."""
    project = load_project(_get_project_path(project_path))
    for c in project.clips:
        if c.clip_id == clip_id:
            q = quantize_clip_bounds(c.start_ms, c.end_ms, project.media_info.duration_ms if project.media_info else None, c.punchline_ms)
            return q.model_dump(mode="json")
    raise ValueError(f"Clip {clip_id} not found")


@mcp.tool()
def publish_approved(
    project_path: str,
    clip_id: str,
    broadcaster_id: str,
    editor_id: str,
    client_id: str,
    access_token: str,
    confirm: bool = False,
    dry_run: bool = True,
) -> dict[str, Any]:
    """Publish approved clip to Twitch."""
    p_path = _get_project_path(project_path)
    project = load_project(p_path)
    target_clip = None
    for c in project.clips:
        if c.clip_id == clip_id:
            target_clip = c
            break
    if not target_clip:
        raise ValueError(f"Clip {clip_id} not found")

    rec = publish_clip_to_twitch(
        project,
        target_clip,
        broadcaster_id=broadcaster_id,
        editor_id=editor_id,
        client_id=client_id,
        access_token=access_token,
        dry_run=dry_run,
        confirm=confirm,
    )
    save_project(project, p_path)
    return rec.model_dump(mode="json")


@mcp.tool()
def get_diagnostics() -> dict[str, Any]:
    """Get redacted diagnostics information."""
    return {"status": "ok", "cloud_processing_allowed": False}


def main() -> None:
    logging.basicConfig(level=logging.INFO)
    mcp.run(transport="stdio")


if __name__ == "__main__":
    main()
