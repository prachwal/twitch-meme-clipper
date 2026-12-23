import json
from pathlib import Path

import typer

from twitch_meme_clipper.config import load_config
from twitch_meme_clipper.pipeline.jobs import load_job
from twitch_meme_clipper.pipeline.publication import publish_clip_to_twitch, quantize_clip_bounds
from twitch_meme_clipper.pipeline.service import PipelineService
from twitch_meme_clipper.storage.project_io import load_project, save_project

app = typer.Typer(name="memeclipper", help="Twitch Meme Clipper CLI")

@app.command("create")
def create(vod_url: str = typer.Option(..., "--vod-url", help="Twitch VOD URL")) -> None:
    """Create a new project from a VOD URL."""
    from twitch_meme_clipper.media.twitch_downloader import parse_twitch_vod_id
    vod_id = parse_twitch_vod_id(vod_url)
    vod_dir = Path("projects") / f"vod_{vod_id}"
    vod_dir.mkdir(parents=True, exist_ok=True)
    project_file = vod_dir / "project.clipproj.json"
    from twitch_meme_clipper.models import ClipProject
    project = ClipProject(vod_id=vod_id, vod_url=vod_url)
    save_project(project, project_file)
    typer.echo(f"Created project at {project_file}")

@app.command("download-chat")
def download_chat(project: str = typer.Option(..., "--project", help="Project path")) -> None:
    """Download chat for the project VOD."""
    p_path = Path(project)
    proj = load_project(p_path)
    proj_dir = p_path.parent
    chat_out = proj_dir / "chat.json"
    from twitch_meme_clipper.media.twitch_downloader import (
        build_chat_download_command,
        run_download_command,
    )
    config = load_config()
    cmd = build_chat_download_command(proj.vod_id, chat_out, cli_bin=config.downloader_path)
    run_download_command(cmd)
    proj.chat_path = str(chat_out.resolve())
    save_project(proj, p_path)
    typer.echo(f"Downloaded chat to {chat_out}")

@app.command("detect")
def detect(project: str = typer.Option(..., "--project", help="Project path")) -> None:
    """Detect meme peaks in chat."""
    p_path = Path(project)
    proj = load_project(p_path)
    if not proj.chat_path:
        typer.echo("Error: project has no chat_path", err=True)
        raise typer.Exit(1)
    from twitch_meme_clipper.chat.peak_detector import detect_peaks_from_chat_file
    peaks = detect_peaks_from_chat_file(Path(proj.chat_path))
    typer.echo(f"Detected {len(peaks)} peaks.")

@app.command("run")
def run(
    project: str = typer.Option(..., "--project", help="Project path"),
    plan_only: bool = typer.Option(False, "--plan-only"),
    dry_run: bool = typer.Option(True, "--dry-run/--no-dry-run"),
) -> None:
    """Run full pipeline."""
    p_path = Path(project)
    service = PipelineService()
    job = service.run_pipeline(p_path, plan_only=plan_only, dry_run=dry_run)
    typer.echo(f"Pipeline job {job.job_id} finished with state: {job.state}")

@app.command("status")
def status(job_path: str = typer.Option(..., "--job", help="Job path")) -> None:
    """Get job status."""
    job = load_job(Path(job_path))
    typer.echo(json.dumps(job.model_dump(mode="json"), indent=2))

@app.command("resume")
def resume(job_path: str = typer.Option(..., "--job", help="Job path")) -> None:
    """Resume pipeline job."""
    service = PipelineService()
    job = service.resume_job(Path(job_path))
    typer.echo(f"Job resumed, state: {job.state}")

@app.command("inspect")
def inspect(project: str = typer.Option(..., "--project", help="Project path")) -> None:
    """Inspect project and candidates."""
    proj = load_project(Path(project))
    typer.echo(f"Project VOD: {proj.vod_id}, Clips: {len(proj.clips)}")
    for c in proj.clips:
        typer.echo(f" - [{c.clip_id}] {c.title} ({c.start_ms}ms - {c.end_ms}ms) review: {c.human_review.status}")

@app.command("review")
def review(
    project: str = typer.Option(..., "--project", help="Project path"),
    clip_id: str = typer.Option(..., "--clip-id"),
    action: str = typer.Option("approve", "--action", help="approve or reject"),
) -> None:
    """Approve or reject candidate clip."""
    p_path = Path(project)
    proj = load_project(p_path)
    for c in proj.clips:
        if c.clip_id == clip_id:
            c.human_review.status = "approved" if action == "approve" else "rejected"
            if action == "approve":
                from twitch_meme_clipper.ai.openrouter_client import compute_approval_hash
                c.human_review.approved_content_hash = compute_approval_hash(proj.vod_id or "", c.start_ms, c.end_ms, c.title)
            save_project(proj, p_path)
            typer.echo(f"Clip {clip_id} marked as {c.human_review.status}")
            return
    typer.echo(f"Clip {clip_id} not found", err=True)

@app.command("preview-publish")
def preview_publish(
    project: str = typer.Option(..., "--project", help="Project path"),
    clip_id: str = typer.Option(..., "--clip-id"),
) -> None:
    """Preview publication quantization."""
    proj = load_project(Path(project))
    for c in proj.clips:
        if c.clip_id == clip_id:
            q = quantize_clip_bounds(c.start_ms, c.end_ms, proj.media_info.duration_ms if proj.media_info else None, c.punchline_ms)
            typer.echo(json.dumps(q.model_dump(mode="json"), indent=2))
            return
    typer.echo(f"Clip {clip_id} not found", err=True)

@app.command("publish")
def publish(
    project: str = typer.Option(..., "--project", help="Project path"),
    clip_id: str = typer.Option(..., "--clip-id"),
    broadcaster_id: str = typer.Option(..., "--broadcaster-id"),
    editor_id: str = typer.Option(..., "--editor-id"),
    client_id: str = typer.Option(..., "--client-id"),
    access_token: str = typer.Option(..., "--access-token"),
    confirm: bool = typer.Option(False, "--confirm"),
    dry_run: bool = typer.Option(True, "--dry-run/--no-dry-run"),
) -> None:
    """Publish approved clip to Twitch."""
    proj = load_project(Path(project))
    target = None
    for c in proj.clips:
        if c.clip_id == clip_id:
            target = c
            break
    if not target:
        typer.echo(f"Clip {clip_id} not found", err=True)
        raise typer.Exit(1)

    rec = publish_clip_to_twitch(
        proj,
        target,
        broadcaster_id=broadcaster_id,
        editor_id=editor_id,
        client_id=client_id,
        access_token=access_token,
        confirm=confirm,
        dry_run=dry_run,
    )
    save_project(proj, Path(project))
    typer.echo(json.dumps(rec.model_dump(mode="json"), indent=2))

@app.command("doctor")
def doctor(
    json_output: bool = typer.Option(False, "--json", help="Output JSON diagnostics"),
) -> None:
    """Check dependencies, binary versions, disk space, and env keys (boolean only)."""
    import os
    import shutil
    import subprocess

    from twitch_meme_clipper.media.twitch_downloader import resolve_twitch_downloader_cli

    cfg = load_config()
    cli_bin = resolve_twitch_downloader_cli(cfg.downloader_path)
    binaries: dict[str, dict[str, str | bool | None]] = {}
    for name, candidate in (
        ("TwitchDownloaderCLI", cli_bin),
        ("ffmpeg", cfg.ffmpeg_path),
        ("ffprobe", cfg.ffprobe_path),
    ):
        found = shutil.which(candidate) or (candidate if Path(candidate).is_file() else None)
        ver = None
        if found:
            try:
                flag = "--version" if name == "TwitchDownloaderCLI" else "-version"
                proc = subprocess.run(
                    [found, flag],
                    capture_output=True,
                    text=True,
                    encoding="utf-8",
                    errors="replace",
                    check=False,
                    timeout=5,
                )
                first_line = (proc.stdout or proc.stderr or "").splitlines()
                ver = first_line[0][:120] if first_line else None
            except (subprocess.SubprocessError, OSError):
                ver = None
        binaries[name] = {"available": bool(found), "path": found, "version": ver}

    cfg.project_root.mkdir(parents=True, exist_ok=True)
    disk = shutil.disk_usage(cfg.project_root)
    openrouter_ok = bool(os.environ.get("OPENROUTER_API_KEY", "").strip())
    twitch_ok = bool(os.environ.get("TWITCH_CLIENT_ID", "").strip())
    report = {
        "TwitchDownloaderCLI": binaries["TwitchDownloaderCLI"],
        "ffmpeg": binaries["ffmpeg"],
        "ffprobe": binaries["ffprobe"],
        "OPENROUTER_API_KEY": openrouter_ok,
        "TWITCH_CLIENT_ID": twitch_ok,
        "binaries": binaries,
        "free_disk_mb": round(disk.free / (1024 * 1024), 1),
        "keys_configured": {
            "OPENROUTER_API_KEY": openrouter_ok,
            "TWITCH_CLIENT_ID": twitch_ok,
        },
        "cloud_processing_allowed": cfg.cloud_processing_allowed,
    }
    if json_output:
        typer.echo(json.dumps(report, indent=2))
    else:
        typer.echo(f"Binaries: {binaries}")
        typer.echo(f"Free disk: {report['free_disk_mb']} MB")


def main() -> None:
    app()


if __name__ == "__main__":
    main()
