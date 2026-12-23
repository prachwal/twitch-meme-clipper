import json
import os
from pathlib import Path
from typing import Literal

from pydantic import BaseModel, Field


class WindowJobState(BaseModel):
    window_id: str
    stage: str = "pending"
    state: Literal["pending", "running", "succeeded", "failed", "blocked", "cancelled"] = "pending"
    input_hash: str = ""
    error: str | None = None
    attempt: int = 0


class PipelineJob(BaseModel):
    job_id: str
    project_path: str
    vod_id: str = ""
    stage: str = "discover"
    state: Literal["pending", "running", "succeeded", "partial", "completed_no_candidates", "blocked_missing_chat", "failed", "cancelled"] = "pending"
    plan_only: bool = False
    dry_run: bool = True
    planned_audio_seconds: float = 0.0
    cost_estimate_usd: float = 0.0
    cost_actual_usd: float = 0.0
    windows: dict[str, WindowJobState] = Field(default_factory=dict)
    errors: list[str] = Field(default_factory=list)
    started_at: str = ""
    finished_at: str = ""
    heartbeat: str = ""


def save_job(job: PipelineJob, job_path: Path) -> None:
    job_path.parent.mkdir(parents=True, exist_ok=True)
    tmp_path = job_path.with_suffix(".tmp")
    data = job.model_dump(mode="json")
    tmp_path.write_text(json.dumps(data, indent=2, ensure_ascii=False), encoding="utf-8")
    os.replace(tmp_path, job_path)


def load_job(job_path: Path) -> PipelineJob:
    data = json.loads(job_path.read_text(encoding="utf-8"))
    return PipelineJob.model_validate(data)


def resume_job(job_path: Path, config=None) -> PipelineJob:
    job = load_job(job_path)
    from twitch_meme_clipper.pipeline.service import PipelineService
    service = PipelineService(config=config)
    # Re-run or resume pipeline logic
    p_path = Path(job.project_path)
    return service.run_pipeline(p_path, job_id=job.job_id)
