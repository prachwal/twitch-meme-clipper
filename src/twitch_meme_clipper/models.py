import uuid
from typing import Literal

from pydantic import BaseModel, Field, model_validator


class MediaInfo(BaseModel):
    path: str
    duration_ms: int
    width: int | None = None
    height: int | None = None
    fps: float | None = None
    has_video: bool = True
    has_audio: bool = True
    codec_video: str | None = None
    codec_audio: str | None = None


class TranscriptWord(BaseModel):
    word: str
    start_ms: int
    end_ms: int


class TranscriptSegment(BaseModel):
    start_ms: int
    end_ms: int
    text: str
    words: list[TranscriptWord] = Field(default_factory=list)
    confidence: float | None = None


class TranscriptResult(BaseModel):
    model: str
    language: str | None = None
    text: str
    segments: list[TranscriptSegment] = Field(default_factory=list)
    origin_ms: int = 0
    timestamp_quality: Literal["word", "segment", "text_only"] = "segment"
    provider: str | None = None


class MemeAnalysis(BaseModel):
    model: str
    verdict: Literal["accept", "review", "reject"] = "review"
    score: int = Field(ge=0, le=100)
    confidence: float = Field(ge=0.0, le=1.0)
    category: str = "other"
    title: str = "Nowy klip"
    start_ms: int | None = None
    end_ms: int | None = None
    punchline_ms: int | None = None
    explanation: str = ""
    is_false_alarm: bool = False
    risk_flags: list[str] = Field(default_factory=list)
    subscores: dict[str, int] = Field(default_factory=dict)
    evidence_ids: list[str] = Field(default_factory=list)
    requires_visual_review: bool = False


CoverageStatus = Literal["complete", "complete-empty", "partial", "missing"]
AlignmentStatus = Literal["verified", "estimated", "unknown"]
PublicationStatus = Literal["none", "queued", "submitted", "confirmed", "failed", "uncertain"]


class MediaArtifact(BaseModel):
    artifact_id: str
    vod_id: str
    window_id: str | None = None
    path: str
    sha256: str = ""
    source_kind: Literal["full", "trimmed"] = "trimmed"
    cli_start_ms: int = 0
    cli_end_ms: int = 0
    actual_origin_ms: int | None = None
    measured_duration_ms: int = 0
    alignment: AlignmentStatus = "unknown"
    trim_mode: str = "Exact"
    tool_version: str = ""


class AudioWindow(BaseModel):
    window_id: str
    vod_id: str
    peak_ids: list[str] = Field(default_factory=list)
    start_ms: int = Field(ge=0)
    end_ms: int = Field(gt=0)
    origin_ms: int = Field(default=0, ge=0)
    coverage: CoverageStatus = "missing"
    alignment: AlignmentStatus = "unknown"
    artifact_ref: str | None = None
    state: Literal["pending", "running", "succeeded", "failed", "blocked", "cancelled"] = "pending"
    error: str | None = None


class HumanReview(BaseModel):
    status: Literal["pending", "approved", "rejected"] = "pending"
    reviewed_by: str | None = None
    reviewed_at: str | None = None
    approved_content_hash: str | None = None


class PublicationRecord(BaseModel):
    request_hash: str
    clip_id: str | None = None
    url: str | None = None
    edit_url: str | None = None
    status: PublicationStatus = "none"
    requested_start_ms: int = 0
    requested_end_ms: int = 0
    effective_start_ms: int = 0
    effective_end_ms: int = 0
    observed_offset_s: float | None = None
    observed_duration_s: float | None = None
    error: str | None = None
    updated_at: str = ""


class ClipSegment(BaseModel):
    id: str = Field(default_factory=lambda: uuid.uuid4().hex[:8])
    title: str = "Nowy klip"
    start_ms: int = Field(ge=0)
    end_ms: int = Field(gt=0)
    punchline_ms: int | None = None
    status: Literal["draft", "approved", "rejected", "exported"] = "draft"
    preview_media_path: str | None = None
    export_path: str | None = None
    notes: str = ""
    transcript: TranscriptResult | None = None
    analysis: MemeAnalysis | None = None
    window_id: str | None = None
    peak_ids: list[str] = Field(default_factory=list)
    artifact_ref: str | None = None
    ai_recommendation: Literal["accept", "review", "reject"] | None = None
    human_review: HumanReview = Field(default_factory=HumanReview)
    publication: PublicationRecord | None = None
    duplicate_of: str | None = None

    @model_validator(mode="after")
    def validate_duration(self) -> "ClipSegment":
        if self.end_ms <= self.start_ms:
            raise ValueError("end_ms must be greater than start_ms")
        return self

    @property
    def duration_ms(self) -> int:
        return self.end_ms - self.start_ms

    @property
    def is_twitch_valid(self) -> bool:
        return 5000 <= self.duration_ms <= 60000


class ClipProject(BaseModel):
    schema_version: str = "1.0"
    source_media_path: str = ""
    media_info: MediaInfo | None = None
    clips: list[ClipSegment] = Field(default_factory=list)
    vod_id: str | None = None
    vod_url: str | None = None
    chat_path: str | None = None
    audio_path: str | None = None
    video_path: str | None = None
    broadcaster_id: str | None = None
    vod_duration_ms: int | None = None
    chat_coverage: CoverageStatus = "missing"
    normalized_chat_path: str | None = None
    audio_windows: list[AudioWindow] = Field(default_factory=list)
    artifacts: dict[str, MediaArtifact] = Field(default_factory=dict)
