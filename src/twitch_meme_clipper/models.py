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


class TranscriptResult(BaseModel):
    model: str
    language: str | None = None
    text: str
    segments: list[TranscriptSegment] = Field(default_factory=list)
    origin_ms: int = 0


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
