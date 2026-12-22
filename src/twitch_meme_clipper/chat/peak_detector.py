import json
import logging
import statistics
from pathlib import Path
from typing import Any

from pydantic import BaseModel

logger = logging.getLogger(__name__)

LAUGH_KEYWORDS = [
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
]


class ChatPeak(BaseModel):
    peak_ms: int
    window_start_ms: int
    window_end_ms: int
    score: float
    message_count: int
    unique_users: int
    laugh_hits: int
    sample_messages: list[str]


def detect_peaks_from_chat_file(
    chat_path: Path,
    window_sec: int = 5,
    min_unique_users: int = 3,
    max_peaks: int = 20,
    pre_ms: int = 60000,
    post_ms: int = 25000,
) -> list[ChatPeak]:
    logger.info("Detecting chat peaks from %s (window=%ds, min_users=%d)", chat_path, window_sec, min_unique_users)
    if not chat_path.exists():
        logger.warning("Chat file does not exist: %s", chat_path)
        return []

    try:
        with open(chat_path, "r", encoding="utf-8") as f:
            data = json.load(f)
    except Exception:
        logger.exception("Failed to load chat json from %s", chat_path)
        return []

    comments = []
    if isinstance(data, dict):
        comments = data.get("comments", [])
    elif isinstance(data, list):
        comments = data

    if not comments:
        return []

    window_ms = window_sec * 1000
    bins: dict[int, dict[str, Any]] = {}

    for c in comments:
        if not isinstance(c, dict):
            continue
        offset_sec = c.get("content_offset_seconds")
        if offset_sec is None:
            continue
        try:
            offset_ms = int(float(offset_sec) * 1000)
        except (ValueError, TypeError):
            continue

        if offset_ms < 0:
            continue

        commenter = c.get("commenter") or {}
        if not isinstance(commenter, dict):
            commenter = {}
        user_id = str(commenter.get("_id") or c.get("commenter_id") or "anon")

        msg_obj = c.get("message") or {}
        if not isinstance(msg_obj, dict):
            msg_obj = {}
        text = str(msg_obj.get("body") or c.get("text") or "")

        bin_idx = offset_ms // window_ms
        if bin_idx not in bins:
            bins[bin_idx] = {
                "messages": [],
                "user_ids": set(),
                "laugh_hits": 0,
            }

        b = bins[bin_idx]
        b["messages"].append((offset_ms, user_id, text))
        b["user_ids"].add(user_id)

        text_lower = text.lower()
        if any(kw in text_lower for kw in LAUGH_KEYWORDS):
            b["laugh_hits"] += 1

    if not bins:
        return []

    non_empty_counts = [len(b["messages"]) for b in bins.values()]
    median_count = statistics.median(non_empty_counts) if non_empty_counts else 1.0
    mad_count = statistics.median([abs(c - median_count) for c in non_empty_counts]) if non_empty_counts else 0.0
    mad_count = max(mad_count, 1.0)
    median_count = max(median_count, 1.0)

    raw_peaks: list[dict[str, Any]] = []

    for bin_idx, b in bins.items():
        msg_count = len(b["messages"])
        unique_users = len(b["user_ids"])
        laugh_hits = b["laugh_hits"]

        z_count = (msg_count - median_count) / mad_count
        score = z_count + 0.5 * laugh_hits

        peak_ms = bin_idx * window_ms + (window_ms // 2)

        passes = (unique_users >= min_unique_users) and (z_count >= 1.5)
        if not passes and unique_users >= min_unique_users and msg_count >= 3 and z_count >= 0.5:
            passes = True

        if passes:
            raw_peaks.append({
                "peak_ms": peak_ms,
                "score": float(score),
                "message_count": msg_count,
                "unique_users": unique_users,
                "laugh_hits": laugh_hits,
                "messages": b["messages"],
            })

    # Fallback if no peaks passed standard filtering but we have high message count bins
    if not raw_peaks and bins:
        sorted_bins = sorted(bins.items(), key=lambda x: len(x[1]["messages"]), reverse=True)
        for bin_idx, b in sorted_bins[:max_peaks]:
            msg_count = len(b["messages"])
            unique_users = len(b["user_ids"])
            if unique_users >= min_unique_users and msg_count >= 3:
                peak_ms = bin_idx * window_ms + (window_ms // 2)
                raw_peaks.append({
                    "peak_ms": peak_ms,
                    "score": float(msg_count),
                    "message_count": msg_count,
                    "unique_users": unique_users,
                    "laugh_hits": b["laugh_hits"],
                    "messages": b["messages"],
                })

    # Sort descending by score
    raw_peaks.sort(key=lambda x: x["score"], reverse=True)

    # Merge peaks within 15000 ms
    merged: list[dict[str, Any]] = []
    for p in raw_peaks:
        to_merge = False
        for m in merged:
            if abs(p["peak_ms"] - m["peak_ms"]) <= 15000:
                # Merge into existing
                if p["score"] > m["score"]:
                    m["peak_ms"] = p["peak_ms"]
                    m["score"] = p["score"]
                m["message_count"] += p["message_count"]
                m["laugh_hits"] += p["laugh_hits"]
                # combine messages/users
                m["messages"].extend(p["messages"])
                to_merge = True
                break
        if not to_merge:
            merged.append(p)

    merged.sort(key=lambda x: x["score"], reverse=True)
    final_peaks = merged[:max_peaks]

    chat_peaks: list[ChatPeak] = []
    for p in final_peaks:
        peak_ms = p["peak_ms"]
        window_start_ms = max(0, peak_ms - pre_ms)
        window_end_ms = peak_ms + post_ms

        # Extract up to 5 sample messages (text only, no usernames)
        msgs = p["messages"]
        sample_texts = [m[2] for m in msgs if m[2].strip()]
        # take up to 5 diverse or recent sample messages
        sample_messages = sample_texts[:5]

        chat_peaks.append(
            ChatPeak(
                peak_ms=peak_ms,
                window_start_ms=window_start_ms,
                window_end_ms=window_end_ms,
                score=round(p["score"], 2),
                message_count=p["message_count"],
                unique_users=p["unique_users"],
                laugh_hits=p["laugh_hits"],
                sample_messages=sample_messages,
            )
        )

    logger.info("Detected %d chat peaks", len(chat_peaks))
    return chat_peaks


def extract_correlated_chat(
    chat_path: Path,
    start_ms: int,
    end_ms: int,
    pre_ms: int = 5000,
    post_ms: int = 15000,
    max_messages: int = 40,
) -> dict[str, Any]:
    window_start = max(0, start_ms - pre_ms)
    window_end = end_ms + post_ms

    if not chat_path.exists():
        return {
            "window_start_ms": window_start,
            "window_end_ms": window_end,
            "total_messages": 0,
            "unique_users": 0,
            "laugh_hits": 0,
            "alert_or_bot_hits": 0,
            "messages": [],
        }

    try:
        with open(chat_path, "r", encoding="utf-8") as f:
            data = json.load(f)
    except Exception:
        logger.exception("Failed to load chat json from %s", chat_path)
        return {
            "window_start_ms": window_start,
            "window_end_ms": window_end,
            "total_messages": 0,
            "unique_users": 0,
            "laugh_hits": 0,
            "alert_or_bot_hits": 0,
            "messages": [],
        }

    comments = []
    if isinstance(data, dict):
        comments = data.get("comments", [])
    elif isinstance(data, list):
        comments = data

    filtered_messages: list[tuple[int, str]] = []
    unique_user_set: set[str] = set()
    laugh_hits = 0
    alert_or_bot_hits = 0

    bot_alert_keywords = ["gifted", "gifting", "watch streak", "subscribed", "raided"]

    for c in comments:
        if not isinstance(c, dict):
            continue
        offset_sec = c.get("content_offset_seconds")
        if offset_sec is None:
            continue
        try:
            offset_ms = int(float(offset_sec) * 1000)
        except (ValueError, TypeError):
            continue

        if not (window_start <= offset_ms <= window_end):
            continue

        commenter = c.get("commenter") or {}
        if not isinstance(commenter, dict):
            commenter = {}
        user_id = str(commenter.get("_id") or c.get("commenter_id") or "anon")
        unique_user_set.add(user_id)

        msg_obj = c.get("message") or {}
        if not isinstance(msg_obj, dict):
            msg_obj = {}
        text = str(msg_obj.get("body") or c.get("text") or "").strip()

        filtered_messages.append((offset_ms, text))

        text_lower = text.lower()
        if any(kw in text_lower for kw in LAUGH_KEYWORDS):
            laugh_hits += 1

        if text.startswith("!") or any(kw in text_lower for kw in bot_alert_keywords):
            alert_or_bot_hits += 1

    total_messages = len(filtered_messages)
    unique_users = len(unique_user_set)

    # Sample or limit messages up to max_messages
    sampled = filtered_messages[:max_messages]
    formatted_messages = [{"offset_ms": m[0], "text": m[1]} for m in sampled]

    return {
        "window_start_ms": window_start,
        "window_end_ms": window_end,
        "total_messages": total_messages,
        "unique_users": unique_users,
        "laugh_hits": laugh_hits,
        "alert_or_bot_hits": alert_or_bot_hits,
        "messages": formatted_messages,
    }
