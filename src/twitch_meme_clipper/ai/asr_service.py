import hashlib
import json
import logging
import os
from pathlib import Path

from twitch_meme_clipper.ai.openrouter_client import OpenRouterClient
from twitch_meme_clipper.models import TranscriptResult, TranscriptSegment, TranscriptWord

logger = logging.getLogger(__name__)

def transcribe_with_cache(
    audio_path: Path,
    cache_dir: Path,
    client: OpenRouterClient,
    model: str = "openai/whisper-large-v3-turbo",
    language: str = "pl",
    origin_ms: int = 0,
    provider_order: list[str] | None = None,
    cloud_processing_allowed: bool = True,
) -> TranscriptResult:
    if not cloud_processing_allowed:
        raise PermissionError("Cloud processing is disabled (cloud_processing_allowed=False)")

    sha_hash = hashlib.sha256()
    with open(audio_path, "rb") as f:
        while True:
            chunk = f.read(8192)
            if not chunk:
                break
            sha_hash.update(chunk)
    audio_sha256 = sha_hash.hexdigest()

    po_str = json.dumps(provider_order, sort_keys=True) if provider_order else ""
    key_raw = f"{audio_sha256}:{model}:{language}:{po_str}:v1"
    cache_key = hashlib.sha256(key_raw.encode("utf-8")).hexdigest()[:16]

    cache_dir.mkdir(parents=True, exist_ok=True)
    cache_file = cache_dir / f"{cache_key}.json"

    if cache_file.exists():
        logger.debug("Loading transcript from cache: %s", cache_file)
        try:
            with open(cache_file, "r", encoding="utf-8") as f:
                data = json.load(f)
            cached_result = TranscriptResult.model_validate(data)
            return _remap_transcript(cached_result, origin_ms)
        except Exception as exc:  # noqa: BLE001
            logger.warning("Failed to load cache file %s: %s. Re-transcribing.", cache_file, exc)

    result = client.transcribe_audio(
        audio_path=audio_path,
        model=model,
        language=language,
        origin_ms=0,
        provider_order=provider_order,
    )

    temp_file = cache_file.with_suffix(".tmp")
    with open(temp_file, "w", encoding="utf-8") as f:
        f.write(result.model_dump_json(indent=2))
    os.replace(temp_file, cache_file)

    return _remap_transcript(result, origin_ms)

def _remap_transcript(transcript: TranscriptResult, delta_ms: int) -> TranscriptResult:
    if delta_ms == 0:
        return transcript
    new_segments = []
    for seg in transcript.segments:
        new_words = [
            TranscriptWord(
                word=w.word,
                start_ms=w.start_ms + delta_ms,
                end_ms=w.end_ms + delta_ms,
            )
            for w in seg.words
        ]
        new_segments.append(
            TranscriptSegment(
                start_ms=seg.start_ms + delta_ms,
                end_ms=seg.end_ms + delta_ms,
                text=seg.text,
                words=new_words,
                confidence=seg.confidence,
            )
        )
    return TranscriptResult(
        model=transcript.model,
        language=transcript.language,
        text=transcript.text,
        segments=new_segments,
        origin_ms=transcript.origin_ms + delta_ms,
        timestamp_quality=transcript.timestamp_quality,
        provider=transcript.provider,
    )
