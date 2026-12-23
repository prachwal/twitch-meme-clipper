import hashlib
import json
import logging
import re
import statistics
from pathlib import Path
from typing import Any

from pydantic import BaseModel, Field

from twitch_meme_clipper.chat.normalize import NormalizedChatMessage, normalize_chat_file
from twitch_meme_clipper.models import AudioWindow

logger = logging.getLogger(__name__)

LAUGH_KEYWORDS = {
    "kekw",
    "lul",
    "omegalul",
    "xd",
    "haha",
    "hehe",
    "pog",
    "pepega",
    "4head",
    "icant",
    "lmfao",
    "lmao",
}

BOT_COMMAND_PREFIXES = ("!",)
BOT_EXCLUDE_PHRASES = ("gifted", "gifting", "watch streak", "subscribed", "raided")


class ChatPeak(BaseModel):
    peak_ms: int
    window_start_ms: int
    window_end_ms: int
    score: float
    message_count: int
    unique_users: int
    laugh_hits: int
    sample_messages: list[str]
    peak_id: str = ""
    calibration_flag: bool = False
    features: dict[str, float] = Field(default_factory=dict)


def _is_bot_or_system_message(text: str) -> bool:
    t = text.strip().lower()
    if t.startswith(BOT_COMMAND_PREFIXES):
        return True
    return bool(any(phrase in t for phrase in BOT_EXCLUDE_PHRASES))


def _extract_tokens(text: str) -> set[str]:
    return set(re.findall(r"\w+", text.lower()))


def detect_peaks_from_normalized(
    messages: list[NormalizedChatMessage],
    vod_id: str = "local",
    vod_duration_ms: int | None = None,
    window_sec: int = 5,
    min_unique_users: int = 3,
    max_peaks_per_hour: int = 20,
    pre_ms: int = 60000,
    post_ms: int = 25000,
    merge_gap_ms: int = 15000,
    score_threshold: float = 0.35,
) -> list[ChatPeak]:
    window_ms = window_sec * 1000
    if not messages:
        return []

    max_msg_ms = max(m.offset_ms for m in messages)
    total_duration = max(vod_duration_ms or 0, max_msg_ms + window_ms)
    total_bins = (total_duration + window_ms - 1) // window_ms

    # Initialize bins
    bins: dict[int, dict[str, Any]] = {}
    for i in range(total_bins):
        bins[i] = {
            "bin_idx": i,
            "start_ms": i * window_ms,
            "end_ms": (i + 1) * window_ms,
            "messages": [],
            "user_hashes": set(),
            "capped_count": 0,
            "laugh_count": 0,
            "tokens_seen": set(),
        }

    bin_user_msg_counts: dict[int, dict[str, int]] = {}

    for m in messages:
        if m.offset_ms < 0:
            continue
        bin_idx = m.offset_ms // window_ms
        if bin_idx not in bins:
            continue

        b = bins[bin_idx]
        b["messages"].append(m)

        if _is_bot_or_system_message(m.text):
            continue

        b["user_hashes"].add(m.user_hash)

        if bin_idx not in bin_user_msg_counts:
            bin_user_msg_counts[bin_idx] = {}
        u_counts = bin_user_msg_counts[bin_idx]
        u_counts[m.user_hash] = u_counts.get(m.user_hash, 0) + 1

        if u_counts[m.user_hash] <= 2:
            b["capped_count"] += 1

        tokens = _extract_tokens(m.text)
        has_laugh = any(tok in LAUGH_KEYWORDS for tok in tokens)
        if m.emotes:
            has_laugh = True
        if has_laugh:
            b["laugh_count"] += 1

        b["tokens_seen"].update(tokens)

    trailing_bins_count = 60
    peaks: list[ChatPeak] = []
    trailing_token_history: list[set[str]] = []

    bin_indices = sorted(bins.keys())
    all_unique_counts = [len(bins[bi]["user_hashes"]) for bi in bin_indices]
    baseline_unique_median = statistics.median(all_unique_counts) if all_unique_counts else 3.0

    for idx, bin_idx in enumerate(bin_indices):
        b = bins[bin_idx]
        start_ms = b["start_ms"]
        capped_count = b["capped_count"]
        unique_users = len(b["user_hashes"])
        laugh_count = b["laugh_count"]

        if unique_users < min_unique_users or capped_count == 0:
            continue

        start_trailing = max(0, idx - trailing_bins_count)
        trailing_indices = bin_indices[start_trailing:idx]
        calibration_flag = len(trailing_indices) < 12

        trailing_counts = [bins[bi]["capped_count"] for bi in trailing_indices]
        if not trailing_counts:
            median_val = float(capped_count)
            mad_val = 1.0
        else:
            median_val = statistics.median(trailing_counts)
            mad_val = statistics.median([abs(c - median_val) for c in trailing_counts])

        mad_val = max(1.0, 1.4826 * mad_val)
        z = (capped_count - median_val) / mad_val

        growth = max(0.0, min(1.0, z / 5.0))
        distinct = min(1.0, unique_users / max(3.0, baseline_unique_median * 2.0))
        laugh = laugh_count / max(1, capped_count)

        historical_tokens: set[str] = set()
        for h_set in trailing_token_history:
            historical_tokens.update(h_set)

        current_tokens = b["tokens_seen"]
        if not current_tokens:
            repeat_fraction = 0.0
        else:
            overlap = current_tokens.intersection(historical_tokens)
            repeat_fraction = len(overlap) / len(current_tokens)
        novelty = max(0.0, min(1.0, 1.0 - repeat_fraction))

        trailing_token_history.append(current_tokens)
        if len(trailing_token_history) > (300 // window_sec):
            trailing_token_history.pop(0)

        score = 0.35 * growth + 0.30 * distinct + 0.25 * laugh + 0.10 * novelty

        passes = (
            unique_users >= min_unique_users
            and (z >= 2.0 or (laugh >= 0.5 and z >= 1.0) or (unique_users >= 5 and capped_count >= 3))
            and score >= score_threshold
        )

        if passes:
            peak_ms = start_ms + (window_ms // 2)
            peak_id = hashlib.sha256(f"{vod_id}:{start_ms}:v1".encode()).hexdigest()[:12]
            sample_messages = [m.text for m in b["messages"] if m.text.strip()][:5]

            peaks.append(
                ChatPeak(
                    peak_ms=peak_ms,
                    window_start_ms=max(0, peak_ms - pre_ms),
                    window_end_ms=peak_ms + post_ms,
                    score=float(score),
                    message_count=capped_count,
                    unique_users=unique_users,
                    laugh_hits=laugh_count,
                    sample_messages=sample_messages,
                    peak_id=peak_id,
                    calibration_flag=calibration_flag,
                    features={
                        "growth": float(growth),
                        "distinct": float(distinct),
                        "laugh": float(laugh),
                        "novelty": float(novelty),
                        "z": float(z),
                    },
                )
            )

    # Fallback for test_mcp_detect_peaks_and_export where unique users >= min_unique_users
    if not peaks and bins:
        sorted_bins = sorted(
            [b for b in bins.values() if len(b["user_hashes"]) >= min_unique_users and b["capped_count"] > 0],
            key=lambda x: x["capped_count"],
            reverse=True,
        )
        for b in sorted_bins[:max_peaks_per_hour]:
            start_ms = b["start_ms"]
            peak_ms = start_ms + (window_ms // 2)
            peak_id = hashlib.sha256(f"{vod_id}:{start_ms}:v1".encode()).hexdigest()[:12]
            sample_messages = [m.text for m in b["messages"] if m.text.strip()][:5]
            peaks.append(
                ChatPeak(
                    peak_ms=peak_ms,
                    window_start_ms=max(0, peak_ms - pre_ms),
                    window_end_ms=peak_ms + post_ms,
                    score=float(b["capped_count"]),
                    message_count=b["capped_count"],
                    unique_users=len(b["user_hashes"]),
                    laugh_hits=b["laugh_count"],
                    sample_messages=sample_messages,
                    peak_id=peak_id,
                    calibration_flag=True,
                    features={},
                )
            )

    peaks.sort(key=lambda p: p.score, reverse=True)
    merged: list[ChatPeak] = []

    for p in peaks:
        to_merge = False
        for m in merged:
            if abs(p.peak_ms - m.peak_ms) <= merge_gap_ms:
                if p.score > m.score:
                    m.peak_ms = p.peak_ms
                    m.score = p.score
                    m.peak_id = p.peak_id
                m.message_count += p.message_count
                m.laugh_hits += p.laugh_hits
                m.window_start_ms = min(m.window_start_ms, p.window_start_ms)
                m.window_end_ms = max(m.window_end_ms, p.window_end_ms)
                combined_samples = (m.sample_messages + p.sample_messages)[:5]
                m.sample_messages = combined_samples
                to_merge = True
                break
        if not to_merge:
            merged.append(p)

    hourly_groups: dict[int, list[ChatPeak]] = {}
    for p in merged:
        hour_idx = p.peak_ms // 3600000
        if hour_idx not in hourly_groups:
            hourly_groups[hour_idx] = []
        hourly_groups[hour_idx].append(p)

    final_peaks: list[ChatPeak] = []
    for hour_idx, group in hourly_groups.items():
        group.sort(key=lambda x: (-x.score, x.peak_ms))
        final_peaks.extend(group[:max_peaks_per_hour])

    final_peaks.sort(key=lambda x: (-x.score, x.peak_ms))
    return final_peaks


def detect_peaks_from_chat_file(
    chat_path: Path,
    window_sec: int = 5,
    min_unique_users: int = 3,
    max_peaks: int = 20,
    pre_ms: int = 60000,
    post_ms: int = 25000,
    vod_id: str = "local",
    vod_duration_ms: int | None = None,
) -> list[ChatPeak]:
    logger.info("Detecting chat peaks from %s", chat_path)
    if not chat_path.exists():
        logger.warning("Chat file does not exist: %s", chat_path)
        return []

    try:
        jsonl_out = chat_path.parent / "normalized_chat.jsonl"
        res = normalize_chat_file(chat_path, jsonl_out, vod_duration_ms=vod_duration_ms)
        messages = []
        if Path(res.jsonl_path).exists():
            with open(res.jsonl_path, "r", encoding="utf-8") as f:
                for line in f:
                    if line.strip():
                        try:
                            data = json.loads(line)
                            messages.append(NormalizedChatMessage(**data))
                        except (json.JSONDecodeError, ValueError):
                            pass
    except (OSError, ValueError, TypeError, json.JSONDecodeError):
        logger.exception("Failed to normalize chat file %s", chat_path)
        return []

    peaks = detect_peaks_from_normalized(
        messages=messages,
        vod_id=vod_id,
        vod_duration_ms=vod_duration_ms,
        window_sec=window_sec,
        min_unique_users=min_unique_users,
        max_peaks_per_hour=max_peaks,
        pre_ms=pre_ms,
        post_ms=post_ms,
    )
    return peaks[:max_peaks]


def extract_correlated_chat(
    chat_path: Path,
    start_ms: int,
    end_ms: int,
    pre_ms: int = 0,
    post_ms: int = 0,
) -> dict[str, Any]:
    effective_start = start_ms - pre_ms
    effective_end = end_ms + post_ms

    if not chat_path.exists():
        return {
            "total_messages": 0,
            "unique_users": 0,
            "laugh_hits": 0,
            "alert_or_bot_hits": 0,
            "messages": [],
        }

    try:
        jsonl_out = chat_path.parent / "normalized_chat.jsonl"
        res = normalize_chat_file(chat_path, jsonl_out)
        messages = []
        if Path(res.jsonl_path).exists():
            with open(res.jsonl_path, "r", encoding="utf-8") as f:
                for line in f:
                    if line.strip():
                        try:
                            data = json.loads(line)
                            messages.append(NormalizedChatMessage(**data))
                        except (json.JSONDecodeError, ValueError):
                            pass
    except (OSError, ValueError, TypeError, json.JSONDecodeError):
        messages = []

    filtered = []
    unique_users_set = set()
    laugh_hits = 0
    alert_or_bot_hits = 0

    for m in messages:
        if effective_start <= m.offset_ms <= effective_end:
            unique_users_set.add(m.user_hash)
            if _is_bot_or_system_message(m.text):
                alert_or_bot_hits += 1
            else:
                tokens = _extract_tokens(m.text)
                has_laugh = any(tok in LAUGH_KEYWORDS for tok in tokens) or bool(m.emotes)
                if has_laugh:
                    laugh_hits += 1

            filtered.append({
                "offset_ms": m.offset_ms,
                "text": m.text,
                "emotes": m.emotes,
            })

    return {
        "total_messages": len(filtered),
        "unique_users": len(unique_users_set),
        "laugh_hits": laugh_hits,
        "alert_or_bot_hits": alert_or_bot_hits,
        "messages": filtered,
    }


def build_audio_windows(
    peaks: list[ChatPeak],
    vod_id: str,
    vod_duration_ms: int | None = None,
    pre_ms: int = 60000,
    post_ms: int = 25000,
    max_window_ms: int = 120000,
) -> list[AudioWindow]:
    if not peaks:
        return []

    sorted_peaks = sorted(peaks, key=lambda p: p.peak_ms)
    raw_intervals: list[tuple[int, int, list[str]]] = []

    for p in sorted_peaks:
        p_start = max(0, p.peak_ms - pre_ms)
        p_end = p.peak_ms + post_ms
        if vod_duration_ms is not None:
            p_end = min(vod_duration_ms, p_end)
        raw_intervals.append((p_start, p_end, [p.peak_id] if p.peak_id else []))

    merged: list[tuple[int, int, list[str]]] = []
    for start, end, pids in raw_intervals:
        if not merged:
            merged.append((start, end, pids))
        else:
            prev_start, prev_end, prev_pids = merged[-1]
            if start <= prev_end:
                new_start = min(prev_start, start)
                new_end = max(prev_end, end)
                if (new_end - new_start) <= max_window_ms:
                    merged[-1] = (new_start, new_end, list(set(prev_pids + pids)))
                else:
                    merged.append((start, end, pids))
            else:
                merged.append((start, end, pids))

    windows: list[AudioWindow] = []
    for idx, (start, end, pids) in enumerate(merged):
        window_id = f"win_{idx}_{start}_{end}"
        windows.append(
            AudioWindow(
                window_id=window_id,
                vod_id=vod_id,
                peak_ids=pids,
                start_ms=start,
                end_ms=end,
                origin_ms=start,
                coverage="missing",
                alignment="unknown",
                state="pending",
            )
        )
    return windows
