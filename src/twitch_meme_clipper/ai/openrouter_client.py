import json
import logging
import math
from pathlib import Path
from typing import Any

import httpx

from twitch_meme_clipper.models import (
    MemeAnalysis,
    TranscriptResult,
    TranscriptSegment,
    TranscriptWord,
)

logger = logging.getLogger(__name__)

DEFAULT_STT_MODELS = ["openai/whisper-large-v3-turbo", "openai/whisper-1"]
DEFAULT_LLM_MODELS = [
    "google/gemini-helium",
    "openai/gpt-4o-mini",
    "deepseek/deepseek-v4.1-flash-1214",
    "anthropic/claude-fable-5.2",
]
OPENROUTER_BASE_URL = "https://openrouter.ai/api/v1"


def resolve_api_key(explicit_key: str | None = None) -> str:
    if explicit_key and explicit_key.strip():
        logger.debug("Using explicit API key provided")
        return explicit_key.strip()
    env_key = os_environ_get("OPENROUTER_API_KEY", "").strip()
    if env_key:
        logger.debug("Using API key from OPENROUTER_API_KEY environment variable")
        return env_key
    logger.exception("No OpenRouter API key found (explicit or env)")
    raise ValueError("Brak klucza OPENROUTER_API_KEY")

def os_environ_get(key: str, default: str = "") -> str:
    import os
    return os.environ.get(key, default)


class OpenRouterClient:
    def __init__(
        self,
        api_key: str | None = None,
        base_url: str = OPENROUTER_BASE_URL,
        timeout: float = 120.0,
        model: str = "openai/whisper-large-v3-turbo",
    ):
        self.api_key = api_key
        self.base_url = base_url.rstrip("/")
        self.timeout = timeout
        self.model = model

    def transcribe_audio(
        self,
        audio_path: Path,
        model: str = "openai/whisper-large-v3-turbo",
        language: str = "pl",
        origin_ms: int = 0,
        provider_order: list[str] | None = None,
    ) -> TranscriptResult:
        logger.info("Transcribing audio %s using STT model %s (lang=%s)", audio_path, model, language)
        
        # Validate file size <= 25 MB
        if audio_path.exists():
            file_size = audio_path.stat().st_size
            if file_size > 25 * 1024 * 1024:
                raise ValueError(f"Audio file size {file_size} bytes exceeds 25 MB limit")

        key = resolve_api_key(self.api_key)
        url = f"{self.base_url}/audio/transcriptions"

        actual_headers = {
            "Authorization": f"Bearer {key}",
        }

        data: dict[str, Any] = {
            "model": model,
            "response_format": "verbose_json",
            "timestamp_granularities[]": ["word", "segment"],
        }

        if language and language != "auto":
            data["language"] = language

        if provider_order:
            data["provider"] = json.dumps({"order": provider_order})

        suffix = audio_path.suffix.lower()
        if suffix == ".mp3":
            mime_type = "audio/mpeg"
        elif suffix == ".wav":
            mime_type = "audio/wav"
        elif suffix == ".m4a":
            mime_type = "audio/mp4"
        else:
            mime_type = "application/octet-stream"

        max_retries = 2
        retry_delay = 1.0
        response = None

        for attempt in range(max_retries + 1):
            with open(audio_path, "rb") as f:
                files = {"file": (audio_path.name, f, mime_type)}
                with httpx.Client(timeout=self.timeout) as client:
                    try:
                        response = client.post(url, headers=actual_headers, data=data, files=files)
                    except (httpx.RequestError, httpx.TimeoutException) as exc:
                        if attempt < max_retries:
                            logger.warning("HTTP request failed (%s), retrying...", exc)
                            continue
                        raise

            if response.status_code == 429:
                retry_after = response.headers.get("Retry-After")
                sleep_sec = retry_delay
                if retry_after:
                    try:
                        sleep_sec = min(5.0, float(retry_after))
                    except ValueError:
                        pass
                if attempt < max_retries:
                    logger.warning("Rate limited (429), sleeping for %.1fs and retrying...", sleep_sec)
                    import time
                    time.sleep(sleep_sec)
                    retry_delay *= 2
                    continue
            elif 500 <= response.status_code < 600 and attempt < max_retries:
                logger.warning("Server error (%d), retrying...", response.status_code)
                import time
                time.sleep(retry_delay)
                retry_delay *= 2
                continue
            break

        if response is None or response.status_code != 200:
            status_code = response.status_code if response is not None else 0
            text_body = response.text if response is not None else "No response"
            logger.exception("OpenRouter STT error status %d: %s", status_code, text_body)
            raise RuntimeError(
                f"OpenRouter STT error ({status_code}): {text_body}"
            )

        resp_json = response.json()
        text = resp_json.get("text", "")
        detected_lang = resp_json.get("language", language)

        raw_segments = resp_json.get("segments", [])
        raw_top_words = resp_json.get("words", [])

        segments: list[TranscriptSegment] = []

        for seg in raw_segments:
            seg_start_sec = seg.get("start", 0.0)
            seg_end_sec = seg.get("end", 0.0)
            seg_text = seg.get("text", "").strip()

            s_ms = origin_ms + round(seg_start_sec * 1000)
            e_ms = origin_ms + round(seg_end_sec * 1000)

            # Validate timestamps
            if not (math.isfinite(s_ms) and math.isfinite(e_ms)) or s_ms < 0 or e_ms < 0 or s_ms > e_ms:
                logger.warning("Invalid segment timestamps: start=%s, end=%s", s_ms, e_ms)

            words: list[TranscriptWord] = []
            raw_seg_words = seg.get("words", [])
            for w in raw_seg_words:
                w_text = w.get("word", "").strip()
                w_start = origin_ms + round(w.get("start", seg_start_sec) * 1000)
                w_end = origin_ms + round(w.get("end", seg_end_sec) * 1000)
                words.append(
                    TranscriptWord(word=w_text, start_ms=w_start, end_ms=w_end)
                )

            avg_logprob = seg.get("avg_logprob")
            confidence = None
            if avg_logprob is not None:
                try:
                    confidence = min(1.0, max(0.0, math.exp(float(avg_logprob))))
                except (ValueError, TypeError):
                    pass

            segments.append(
                TranscriptSegment(
                    start_ms=s_ms, end_ms=e_ms, text=seg_text, words=words, confidence=confidence
                )
            )

        # Support top-level words even when segments present with empty seg.words
        if raw_top_words and (not segments or all(not s.words for s in segments)):
            # Assign top-level words to segments by midpoint overlap without duplicates
            assigned_word_hashes = set()
            for seg in segments:
                seg_words = []
                for w in raw_top_words:
                    w_start = origin_ms + round(w.get("start", 0.0) * 1000)
                    w_end = origin_ms + round(w.get("end", 0.0) * 1000)
                    w_mid = (w_start + w_end) / 2.0
                    w_id = f"{w.get('word','')}:{w_start}:{w_end}"
                    if seg.start_ms <= w_mid <= seg.end_ms and w_id not in assigned_word_hashes:
                        assigned_word_hashes.add(w_id)
                        seg_words.append(TranscriptWord(word=w.get("word", "").strip(), start_ms=w_start, end_ms=w_end))
                seg.words = seg_words

        # Determine timestamp quality
        has_words = any(s.words for s in segments) or bool(raw_top_words)
        has_segs = bool(segments)
        if has_words:
            timestamp_quality = "word"
        elif has_segs:
            timestamp_quality = "segment"
        else:
            timestamp_quality = "text_only"

        return TranscriptResult(
            model=model,
            language=detected_lang,
            text=text,
            segments=segments,
            origin_ms=origin_ms,
            timestamp_quality=timestamp_quality,
            provider=resp_json.get("provider"),
        )
    def analyze_transcript(
        self,
        transcript: TranscriptResult,
        model: str = "google/gemini-2.5-flash",
        range_start_ms: int = 0,
        range_end_ms: int = 60000,
        chat_context: dict[str, Any] | None = None,
    ) -> MemeAnalysis:
        logger.info("Analyzing transcript using LLM model %s", model)
        key = resolve_api_key(self.api_key)
        url = f"{self.base_url}/chat/completions"

        headers = {
            "Authorization": f"Bearer {key}",
            "Content-Type": "application/json",
        }

        system_prompt = (
            "You are an expert Twitch clip curator and meme analyst. "
            "Analyze the transcript and chat context to evaluate meme potential, start/end timestamps, and punchline."
        )

        user_content = f"Transcript text: {transcript.text}\nRange: {range_start_ms} - {range_end_ms} ms"
        if chat_context:
            user_content += f"\nChat context: {chat_context}"

        payload = {
            "model": model,
            "messages": [
                {"role": "system", "content": system_prompt},
                {"role": "user", "content": user_content},
            ],
            "response_format": {"type": "json_object"},
        }

        with httpx.Client(timeout=self.timeout) as client:
            response = client.post(url, headers=headers, json=payload)

        if response.status_code != 200:
            logger.exception("OpenRouter LLM error status %d: %s", response.status_code, response.text)
            raise RuntimeError(f"OpenRouter LLM error ({response.status_code}): {response.text}")

        resp_json = response.json()
        choices = resp_json.get("choices", [])
        if not choices:
            raise RuntimeError("OpenRouter LLM returned no choices")

        content = choices[0].get("message", {}).get("content", "{}")
        
        # Strip markdown code blocks if present
        content = content.strip()
        if content.startswith("```"):
            lines = content.splitlines()
            if lines and lines[0].startswith("```"):
                lines = lines[1:]
            if lines and lines[-1].startswith("```"):
                lines = lines[:-1]
            content = "\n".join(lines).strip()

        try:
            data = json.loads(content)
        except json.JSONDecodeError as e:
            logger.exception("Failed to parse LLM JSON response: %s", content)
            raise RuntimeError(f"Failed to parse LLM JSON response: {e}")

        raw_verdict = str(data.get("verdict", "review")).strip().lower()
        verdict_map = {
            "accept": "accept",
            "approved": "accept",
            "yes": "accept",
            "keep": "accept",
            "review": "review",
            "maybe": "review",
            "reject": "reject",
            "rejected": "reject",
            "skip": "reject",
            "ignore": "reject",
            "discard": "reject",
            "false_alarm": "reject",
            "no": "reject",
        }
        normalized_verdict = verdict_map.get(raw_verdict, "review")

        return MemeAnalysis(
            model=model,
            verdict=normalized_verdict,  # type: ignore[arg-type]
            score=data.get("score", 50),
            confidence=data.get("confidence", 0.5),
            category=data.get("category", "other"),
            title=data.get("title", "Nowy klip"),
            start_ms=data.get("start_ms", range_start_ms),
            end_ms=data.get("end_ms", range_end_ms),
            punchline_ms=data.get("punchline_ms"),
            explanation=data.get("explanation", ""),
            is_false_alarm=data.get("is_false_alarm", False),
            risk_flags=data.get("risk_flags", []),
        )
