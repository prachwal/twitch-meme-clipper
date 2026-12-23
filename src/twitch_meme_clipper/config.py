import os
from pathlib import Path

from pydantic import BaseModel, Field


class AppConfig(BaseModel):
    project_root: Path = Path("projects")
    downloader_path: str = "TwitchDownloaderCLI"
    ffmpeg_path: str = "ffmpeg"
    ffprobe_path: str = "ffprobe"
    stt_model: str = "openai/whisper-large-v3-turbo"
    llm_model: str = "google/gemini-helium"
    provider_policy: list[str] | None = None
    language: str = "pl"
    max_audio_seconds_per_job: int = 1800
    max_cost_usd_per_job: float = 1.0
    cloud_processing_allowed: bool = False
    allowed_channels: list[str] = Field(default_factory=list)
    max_clips_per_hour: int = 5


def load_config(path: Path | None = None) -> AppConfig:
    config = AppConfig()
    
    # Read environment variables if present
    if "MEMECLIP_PROJECT_ROOT" in os.environ:
        config.project_root = Path(os.environ["MEMECLIP_PROJECT_ROOT"])
    if "MEMECLIP_DOWNLOADER_PATH" in os.environ:
        config.downloader_path = os.environ["MEMECLIP_DOWNLOADER_PATH"]
    if "MEMECLIP_FFMPEG_PATH" in os.environ:
        config.ffmpeg_path = os.environ["MEMECLIP_FFMPEG_PATH"]
    if "MEMECLIP_FFPROBE_PATH" in os.environ:
        config.ffprobe_path = os.environ["MEMECLIP_FFPROBE_PATH"]
    if "MEMECLIP_STT_MODEL" in os.environ:
        config.stt_model = os.environ["MEMECLIP_STT_MODEL"]
    if "MEMECLIP_LLM_MODEL" in os.environ:
        config.llm_model = os.environ["MEMECLIP_LLM_MODEL"]
    if "MEMECLIP_LANGUAGE" in os.environ:
        config.language = os.environ["MEMECLIP_LANGUAGE"]
    if "MEMECLIP_MAX_AUDIO_SECONDS_PER_JOB" in os.environ:
        try:
            config.max_audio_seconds_per_job = int(os.environ["MEMECLIP_MAX_AUDIO_SECONDS_PER_JOB"])
        except ValueError:
            pass
    if "MEMECLIP_MAX_COST_USD_PER_JOB" in os.environ:
        try:
            config.max_cost_usd_per_job = float(os.environ["MEMECLIP_MAX_COST_USD_PER_JOB"])
        except ValueError:
            pass
    if "MEMECLIP_CLOUD_PROCESSING_ALLOWED" in os.environ:
        val = os.environ["MEMECLIP_CLOUD_PROCESSING_ALLOWED"].strip().lower()
        config.cloud_processing_allowed = val in ("true", "1", "yes", "on")
    if "MEMECLIP_MAX_CLIPS_PER_HOUR" in os.environ:
        try:
            config.max_clips_per_hour = int(os.environ["MEMECLIP_MAX_CLIPS_PER_HOUR"])
        except ValueError:
            pass

    # Optional YAML/JSON loading if path provided and exists
    if path and path.exists():
        import json
        try:
            with open(path, "r", encoding="utf-8") as f:
                data = json.load(f)
                if isinstance(data, dict):
                    config = AppConfig.model_validate({**config.model_dump(), **data})
        except (json.JSONDecodeError, OSError):
            pass

    return config
