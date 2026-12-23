import datetime
import hashlib
import logging
import threading
from pathlib import Path

from twitch_meme_clipper.ai.asr_service import transcribe_with_cache
from twitch_meme_clipper.ai.context_builder import build_llm_context
from twitch_meme_clipper.ai.meme_evaluator import apply_nms_to_clips, validate_llm_evaluation
from twitch_meme_clipper.ai.openrouter_client import OpenRouterClient
from twitch_meme_clipper.chat.normalize import normalize_chat_file
from twitch_meme_clipper.chat.peak_detector import (
    build_audio_windows,
    detect_peaks_from_chat_file,
)
from twitch_meme_clipper.config import AppConfig, load_config
from twitch_meme_clipper.media.window_service import ensure_audio_window, extract_snippet_for_window
from twitch_meme_clipper.models import ClipSegment, HumanReview
from twitch_meme_clipper.pipeline.jobs import PipelineJob, WindowJobState, load_job, save_job
from twitch_meme_clipper.providers.twitch import TwitchHelixClient
from twitch_meme_clipper.storage.project_io import load_project, project_lock, save_project

logger = logging.getLogger(__name__)


class PipelineService:
    def __init__(
        self,
        config: AppConfig | None = None,
        asr_client: OpenRouterClient | None = None,
        helix_client: TwitchHelixClient | None = None,
    ):
        self.config = config or load_config()
        self.asr_client = asr_client or OpenRouterClient(api_key=None, model=self.config.stt_model)
        self.helix_client = helix_client or TwitchHelixClient()

    def run_pipeline(
        self,
        project_path: Path,
        plan_only: bool = False,
        dry_run: bool = True,
        job_id: str | None = None,
        cancel_event: threading.Event | None = None,
        max_peaks: int = 20,
    ) -> PipelineJob:
        p_path = project_path.resolve()
        proj_dir = p_path.parent
        jobs_dir = proj_dir / "jobs"
        jobs_dir.mkdir(parents=True, exist_ok=True)

        j_id = job_id or f"job_{datetime.datetime.now(datetime.UTC).strftime('%Y%m%d_%H%M%S')}"
        job_file = jobs_dir / f"{j_id}.json"

        # Load or create job
        if job_file.exists():
            job = load_job(job_file)
        else:
            job = PipelineJob(
                job_id=j_id,
                project_path=str(p_path),
                plan_only=plan_only,
                dry_run=dry_run,
                started_at=datetime.datetime.now(datetime.UTC).isoformat(),
            )

        job.state = "running"
        job.heartbeat = datetime.datetime.now(datetime.UTC).isoformat()
        save_job(job, job_file)

        with project_lock(p_path):
            project = load_project(p_path)

        job.vod_id = project.vod_id or job.vod_id

        # Stage 1: Discover / Chat
        job.stage = "chat"
        save_job(job, job_file)

        chat_path = Path(project.chat_path) if project.chat_path else (proj_dir / "chat.json")
        if not chat_path.exists():
            # Check project root or subdirs
            alt_chat = proj_dir / "chat.json"
            if alt_chat.exists():
                chat_path = alt_chat
                project.chat_path = str(alt_chat.resolve())
            else:
                job.state = "blocked_missing_chat"
                job.errors.append(f"Missing chat file at {chat_path}")
                job.finished_at = datetime.datetime.now(datetime.UTC).isoformat()
                save_job(job, job_file)
                save_project(project, p_path)
                return job

        # Stage 2: Normalize
        job.stage = "normalize"
        save_job(job, job_file)
        norm_chat_path = proj_dir / "normalized_chat.jsonl"
        normalize_chat_file(chat_path, norm_chat_path)

        # Stage 3: Peaks
        job.stage = "peaks"
        save_job(job, job_file)
        peaks = detect_peaks_from_chat_file(norm_chat_path, max_peaks=max_peaks)

        if not peaks:
            job.state = "completed_no_candidates"
            job.finished_at = datetime.datetime.now(datetime.UTC).isoformat()
            save_job(job, job_file)
            return job

        audio_windows = build_audio_windows(
            peaks,
            vod_id=project.vod_id,
            vod_duration_ms=project.media_info.duration_ms if project.media_info else None,
        )
        total_audio_sec = sum((w.end_ms - w.start_ms) / 1000.0 for w in audio_windows)
        job.planned_audio_seconds = total_audio_sec

        # Cost estimate
        job.cost_estimate_usd = (total_audio_sec / 3600.0) * 0.15 # rough estimate

        for w in audio_windows:
            if w.window_id not in job.windows:
                job.windows[w.window_id] = WindowJobState(window_id=w.window_id, state="pending")

        save_job(job, job_file)

        if plan_only:
            job.state = "succeeded"
            job.finished_at = datetime.datetime.now(datetime.UTC).isoformat()
            save_job(job, job_file)
            with project_lock(p_path):
                save_project(project, p_path)
            return job

        if not self.config.cloud_processing_allowed:
            job.state = "blocked"
            job.errors.append("cloud_processing_allowed=False")
            for w_id in job.windows:
                job.windows[w_id].state = "blocked"
            job.finished_at = datetime.datetime.now(datetime.UTC).isoformat()
            save_job(job, job_file)
            return job

        # Processing windows
        job.stage = "process"
        success_count = 0
        fail_count = 0

        for win in audio_windows:
            if cancel_event and cancel_event.is_set():
                job.state = "cancelled"
                job.finished_at = datetime.datetime.now(datetime.UTC).isoformat()
                save_job(job, job_file)
                return job

            w_state = job.windows[win.window_id]
            # Check resume support
            # Compute input hash for window
            inp_hash = hashlib.sha256(f"{win.start_ms}|{win.end_ms}|{project.vod_id}".encode()).hexdigest()[:16]
            if w_state.state == "succeeded" and w_state.input_hash == inp_hash:
                continue

            w_state.state = "running"
            w_state.attempt += 1
            w_state.input_hash = inp_hash
            save_job(job, job_file)

            try:
                # Ensure audio window asset
                artifact = ensure_audio_window(
                    project, win, proj_dir, downloader_cli=self.config.downloader_path
                )
                if hasattr(artifact, "path"):
                    snippet_out = proj_dir / "windows" / f"snippet_{win.window_id}.mp3"
                    snippet_res = extract_snippet_for_window(
                        artifact,
                        snippet_out,
                        win.start_ms,
                        win.end_ms,
                        ffmpeg_bin=self.config.ffmpeg_path,
                    )
                    snippet_path = snippet_res[0] if isinstance(snippet_res, tuple) else snippet_res
                    origin_ms = (
                        snippet_res[1]
                        if isinstance(snippet_res, tuple)
                        else (artifact.actual_origin_ms or win.start_ms)
                    )
                else:
                    snippet_res = extract_snippet_for_window(
                        project, win, proj_dir, ffmpeg_bin=self.config.ffmpeg_path
                    )
                    snippet_path = snippet_res[0] if isinstance(snippet_res, tuple) else snippet_res
                    origin_ms = snippet_res[1] if isinstance(snippet_res, tuple) else win.start_ms

                # Transcribe with cache
                transcript = transcribe_with_cache(
                    snippet_path,
                    cache_dir=proj_dir / "cache",
                    client=self.asr_client,
                    model=self.config.stt_model,
                    origin_ms=origin_ms,
                    cloud_processing_allowed=self.config.cloud_processing_allowed,
                )

                # LLM Analysis
                llm_ctx = build_llm_context(
                    vod_id=project.vod_id or "local",
                    window_id=win.window_id,
                    start_ms=win.start_ms,
                    end_ms=win.end_ms,
                    transcript=transcript,
                    chat_messages=[],
                )
                analysis = self.asr_client.analyze_transcript(
                    transcript,
                    model=self.config.llm_model,
                    range_start_ms=win.start_ms,
                    range_end_ms=win.end_ms,
                    chat_context=llm_ctx,
                )
                ok_eval, _eval_errs = validate_llm_evaluation(
                    analysis,
                    window_start_ms=win.start_ms,
                    window_end_ms=win.end_ms,
                )

                seg_start = analysis.start_ms if ok_eval and analysis.start_ms is not None else win.start_ms
                seg_end = analysis.end_ms if ok_eval and analysis.end_ms is not None else win.end_ms
                if seg_end <= seg_start:
                    seg_start, seg_end = win.start_ms, win.end_ms

                clip_seg = ClipSegment(
                    id=f"clip_{win.window_id}",
                    window_id=win.window_id,
                    start_ms=seg_start,
                    end_ms=seg_end,
                    punchline_ms=analysis.punchline_ms,
                    title=analysis.title,
                    notes=analysis.explanation,
                    ai_recommendation=analysis.verdict,
                    transcript=transcript,
                    analysis=analysis,
                    human_review=HumanReview(status="pending"),
                    artifact_ref=win.artifact_ref or win.window_id,
                )

                # Append to project clips (replace existing if any)
                project.clips = [c for c in project.clips if c.window_id != win.window_id] + [clip_seg]

                w_state.state = "succeeded"
                w_state.error = None
                success_count += 1
            except Exception as e:
                logger.exception("Failed processing window %s", win.window_id)
                w_state.state = "failed"
                w_state.error = str(e)
                job.errors.append(f"Window {win.window_id}: {e}")
                fail_count += 1

            save_job(job, job_file)

        # Apply NMS
        apply_nms_to_clips(project.clips)

        if fail_count == 0 and success_count > 0:
            job.state = "succeeded"
        elif fail_count > 0 and success_count > 0:
            job.state = "partial"
        elif fail_count > 0 and success_count == 0:
            job.state = "failed"
        else:
            job.state = "succeeded"

        job.finished_at = datetime.datetime.now(datetime.UTC).isoformat()
        save_job(job, job_file)

        with project_lock(p_path):
            save_project(project, p_path)

        return job

    def resume_job(self, job_path: Path, cancel_event: threading.Event | None = None) -> PipelineJob:
        job = load_job(job_path)
        return self.run_pipeline(Path(job.project_path), job_id=job.job_id, cancel_event=cancel_event)
