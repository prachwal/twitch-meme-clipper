import hashlib
import hmac
import json
import math
import os
import tempfile
from datetime import UTC, datetime
from pathlib import Path

from pydantic import BaseModel, Field

from twitch_meme_clipper.models import CoverageStatus


class NormalizedChatMessage(BaseModel):
    message_id: str
    offset_ms: int
    user_hash: str
    text: str
    emotes: list[str] = Field(default_factory=list)


class ChatNormalizationResult(BaseModel):
    jsonl_path: str
    manifest_path: str
    input_sha256: str
    total_raw: int
    kept: int
    rejected_invalid: int
    deduplicated: int
    coverage: CoverageStatus


def normalize_chat_file(
    raw_chat_path: Path,
    output_jsonl_path: Path,
    vod_duration_ms: int | None = None,
    salt: str = "memeclip-local-salt",
) -> ChatNormalizationResult:
    content_bytes = raw_chat_path.read_bytes()
    input_sha256 = hashlib.sha256(content_bytes).hexdigest()
    
    try:
        raw_data = json.loads(content_bytes.decode("utf-8", errors="ignore"))
    except (json.JSONDecodeError, UnicodeDecodeError):
        raw_data = []

    comments = []
    if isinstance(raw_data, dict):
        comments = raw_data.get("comments", [])
    elif isinstance(raw_data, list):
        comments = raw_data

    total_raw = len(comments)
    kept = 0
    rejected_invalid = 0
    
    messages_dict: dict[str, NormalizedChatMessage] = {}

    for c in comments:
        if not isinstance(c, dict):
            rejected_invalid += 1
            continue

        # Extract message_id
        msg_id = c.get("_id") or c.get("id")
        if not msg_id:
            # Canonical fallback hash
            canonical_str = f"{c.get('content_offset_seconds', c.get('offset_ms', 0))}:{c.get('message', {}).get('body', c.get('body', ''))}"
            msg_id = hashlib.sha256(canonical_str.encode("utf-8")).hexdigest()[:16]
        else:
            msg_id = str(msg_id)

        # Extract offset_ms
        offset_ms = c.get("offset_ms")
        if offset_ms is None and "content_offset_seconds" in c:
            try:
                offset_ms = int(float(c["content_offset_seconds"]) * 1000)
            except (ValueError, TypeError):
                pass
        
        if offset_ms is None:
            rejected_invalid += 1
            continue

        try:
            offset_ms = int(offset_ms)
        except (ValueError, TypeError):
            rejected_invalid += 1
            continue

        if math.isnan(offset_ms) or math.isinf(offset_ms) or offset_ms < 0:
            rejected_invalid += 1
            continue

        if vod_duration_ms is not None and offset_ms > vod_duration_ms:
            rejected_invalid += 1
            continue

        # User id hash
        user_id = ""
        user_obj = c.get("commenter") or c.get("user") or {}
        if isinstance(user_obj, dict):
            user_id = str(user_obj.get("_id") or user_obj.get("id") or user_obj.get("name") or "")
        if not user_id:
            user_id = str(c.get("user_id") or "anonymous")

        user_hash = hmac.new(salt.encode("utf-8"), user_id.encode("utf-8"), hashlib.sha256).hexdigest()[:16]

        # Text
        text = ""
        msg_body = c.get("message")
        if isinstance(msg_body, dict):
            text = str(msg_body.get("body") or "")
        elif isinstance(msg_body, str):
            text = msg_body
        else:
            text = str(c.get("body") or c.get("text") or "")

        # Emotes
        emotes = []
        if isinstance(msg_body, dict):
            fragments = msg_body.get("fragments", [])
            for frag in fragments:
                if isinstance(frag, dict):
                    emoticon = frag.get("emoticon")
                    if isinstance(emoticon, dict):
                        eid = emoticon.get("emoticon_id") or emoticon.get("id")
                        if eid:
                            emotes.append(str(eid))

        # Check deduplication
        if msg_id in messages_dict:
            # Duplicate
            continue

        msg_obj = NormalizedChatMessage(
            message_id=msg_id,
            offset_ms=offset_ms,
            user_hash=user_hash,
            text=text,
            emotes=emotes,
        )
        messages_dict[msg_id] = msg_obj
        kept += 1

    deduplicated = max(total_raw - rejected_invalid - kept, 0)

    sorted_messages = sorted(messages_dict.values(), key=lambda m: (m.offset_ms, m.message_id))

    output_jsonl_path.parent.mkdir(parents=True, exist_ok=True)
    manifest_path = output_jsonl_path.with_suffix(".manifest.json")

    # Write JSONL atomically
    fd, tmp_jsonl = tempfile.mkstemp(dir=output_jsonl_path.parent, prefix="chat_", suffix=".tmp")
    tmp_jsonl_path = Path(tmp_jsonl)
    try:
        with os.fdopen(fd, "w", encoding="utf-8") as f:
            for m in sorted_messages:
                f.write(m.model_dump_json() + "\n")
        os.replace(tmp_jsonl_path, output_jsonl_path)
    finally:
        if tmp_jsonl_path.exists():
            try:
                tmp_jsonl_path.unlink()
            except OSError:
                pass

    coverage: CoverageStatus = "complete-empty" if kept == 0 else "complete"

    manifest_data = {
        "input_sha256": input_sha256,
        "downloaded_at": datetime.now(UTC).isoformat(),
        "parser_version": "1.0",
        "total_raw": total_raw,
        "kept": kept,
        "rejected_invalid": rejected_invalid,
        "deduplicated": deduplicated,
        "coverage": coverage,
    }

    fd_m, tmp_manifest = tempfile.mkstemp(dir=manifest_path.parent, prefix="manifest_", suffix=".tmp")
    tmp_manifest_path = Path(tmp_manifest)
    try:
        with os.fdopen(fd_m, "w", encoding="utf-8") as f:
            json.dump(manifest_data, f, indent=2)
        os.replace(tmp_manifest_path, manifest_path)
    finally:
        if tmp_manifest_path.exists():
            try:
                tmp_manifest_path.unlink()
            except OSError:
                pass

    return ChatNormalizationResult(
        jsonl_path=str(output_jsonl_path),
        manifest_path=str(manifest_path),
        input_sha256=input_sha256,
        total_raw=total_raw,
        kept=kept,
        rejected_invalid=rejected_invalid,
        deduplicated=deduplicated,
        coverage=coverage,
    )
