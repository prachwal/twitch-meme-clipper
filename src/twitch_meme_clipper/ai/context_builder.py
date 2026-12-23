import hashlib
import logging
import math
import re
from typing import Any

from twitch_meme_clipper.chat.normalize import NormalizedChatMessage
from twitch_meme_clipper.chat.peak_detector import ChatPeak
from twitch_meme_clipper.models import TranscriptResult

logger = logging.getLogger(__name__)

# Regex patterns for PII redaction
EMAIL_RE = re.compile(r'\b[A-Za-z0-9._%+-]+@[A-Za-z0-9.-]+\.[A-Z|a-z]{2,}\b')
PHONE_RE = re.compile(r'(\+?\d{1,3}[\s.-]?)?\(?\d{3}\)?[\s.-]?\d{3}[\s.-]?\d{4}|\b\d{3}[\s.-]\d{3}[\s.-]\d{4}\b|\b\d{9}\b|\b\+\d{2}\s*\d{3}\s*\d{3}\s*\d{3}\b|\b\+48\s*\d{3}\s*\d{3}\s*\d{3}\b|\b48\d{9}\b')
MENTION_RE = re.compile(r'(?<!\w)@\w+')
TOKEN_RE = re.compile(r'\b(?:sk-[A-Za-z0-9-_]{16,}|bearer\s+[A-Za-z0-9-_]{16,})\b', re.IGNORECASE)
QUERY_PARAM_RE = re.compile(r'(\?[^=\s]+)=([^&\s]+)')

def redact_pii(text: str) -> str:
    if not text:
        return text
    text = TOKEN_RE.sub('[TOKEN]', text)
    text = EMAIL_RE.sub('[EMAIL]', text)
    text = PHONE_RE.sub('[PHONE]', text)
    text = MENTION_RE.sub('@user', text)
    text = QUERY_PARAM_RE.sub(r'\1=[REDACTED]', text)
    return text

def build_llm_context(
    vod_id: str,
    window_id: str,
    start_ms: int,
    end_ms: int,
    transcript: TranscriptResult,
    chat_messages: list[NormalizedChatMessage] | None = None,
    peak: ChatPeak | None = None,
    alignment_status: str = "verified",
    vod_duration_ms: int | None = None,
    max_chat_messages: int = 40,
) -> dict[str, Any]:
    chat_messages = chat_messages or []
    
    limit_end = min(vod_duration_ms, end_ms + 12000) if vod_duration_ms is not None else (end_ms + 12000)
    filtered_chat = [
        msg for msg in chat_messages
        if start_ms <= getattr(msg, "offset_ms", 0) <= limit_end
    ]

    seen_msg_ids = set()
    unique_chat = []
    for msg in filtered_chat:
        mid = getattr(msg, "message_id", "")
        if mid and mid not in seen_msg_ids:
            seen_msg_ids.add(mid)
            unique_chat.append(msg)
        elif not mid:
            unique_chat.append(msg)

    sampled_chat = _sample_chat_messages(unique_chat, start_ms, limit_end, max_chat_messages)

    redacted_segments = []
    for s in transcript.segments:
        raw_id_str = f"{vod_id}:{s.start_ms}:{s.end_ms}:{s.text}"
        seg_id = f"seg_{hashlib.sha256(raw_id_str.encode('utf-8')).hexdigest()[:8]}"
        redacted_words = [
            w.model_copy(update={"word": redact_pii(w.word)})
            for w in s.words
        ]
        redacted_segments.append({
            "id": seg_id,
            "start_ms": s.start_ms,
            "end_ms": s.end_ms,
            "text": redact_pii(s.text),
            "words": [w.model_dump() for w in redacted_words],
            "confidence": s.confidence,
        })

    chat_evidence = []
    for msg in sampled_chat:
        mid = getattr(msg, "message_id", str(getattr(msg, "offset_ms", 0)))
        chat_id = f"chat_{mid[:12]}"
        chat_evidence.append({
            "evidence_id": chat_id,
            "message_id": mid,
            "offset_ms": getattr(msg, "offset_ms", 0),
            "user_hash": getattr(msg, "user_hash", "user"),
            "text": redact_pii(getattr(msg, "text", "")),
        })

    all_evidence_ids = [s["id"] for s in redacted_segments] + [c["evidence_id"] for c in chat_evidence]

    redacted_transcript_text = redact_pii(transcript.text)

    return {
        "schema_version": "1",
        "prompt_version": "1.0",
        "vod_id": vod_id,
        "window_id": window_id,
        "range": {"start_ms": start_ms, "end_ms": end_ms},
        "alignment_status": alignment_status,
        "transcript": {
            "model": transcript.model,
            "language": transcript.language,
            "text": redacted_transcript_text,
            "segments": redacted_segments,
            "origin_ms": transcript.origin_ms,
            "timestamp_quality": transcript.timestamp_quality,
            "provider": transcript.provider,
        },
        "chat": chat_evidence,
        "chat_aggregates": {
            "total_filtered_messages": len(unique_chat),
            "sampled_messages": len(chat_evidence),
        },
        "peak": peak.model_dump() if peak else None,
        "evidence_ids": all_evidence_ids,
    }

def _sample_chat_messages(messages: list, start_ms: int, end_ms: int, max_count: int) -> list:
    if len(messages) <= max_count:
        return messages
    
    duration = max(1, end_ms - start_ms)
    q_len = duration / 4.0
    quarters: list[list] = [[], [], [], []]
    
    for msg in messages:
        off = getattr(msg, "offset_ms", start_ms)
        q_idx = min(3, max(0, int((off - start_ms) / q_len)))
        quarters[q_idx].append(msg)

    def sort_key(m):
        off = getattr(m, "offset_ms", 0)
        mid = getattr(m, "message_id", "")
        return (off, mid)

    sampled = []
    per_quarter = math.ceil(max_count / 4.0)

    for q in quarters:
        q_sorted = sorted(q, key=sort_key)
        seen_users = set()
        distinct_q = []
        rest_q = []
        for m in q_sorted:
            uh = getattr(m, "user_hash", "user")
            if uh not in seen_users:
                seen_users.add(uh)
                distinct_q.append(m)
            else:
                rest_q.append(m)
        chosen_q = (distinct_q + rest_q)[:per_quarter]
        sampled.extend(chosen_q)

    sampled = sorted(sampled, key=sort_key)[:max_count]
    return sampled
