import hashlib
import logging
from datetime import UTC, datetime

from twitch_meme_clipper.models import ClipSegment, HumanReview, MemeAnalysis

logger = logging.getLogger(__name__)

def compute_approval_hash(vod_id: str, start_ms: int, end_ms: int, title: str) -> str:
    raw = f"{vod_id}:{start_ms}:{end_ms}:{title.strip()}"
    return hashlib.sha256(raw.encode("utf-8")).hexdigest()[:16]

def approve_clip(clip: ClipSegment, vod_id: str, reviewer: str = "operator") -> ClipSegment:
    now_iso = datetime.now(UTC).isoformat()
    content_hash = compute_approval_hash(vod_id, clip.start_ms, clip.end_ms, clip.title)
    
    clip.human_review = HumanReview(
        status="approved",
        reviewed_by=reviewer,
        reviewed_at=now_iso,
        approved_content_hash=content_hash,
    )
    clip.status = "approved"
    return clip

def invalidate_approval_if_changed(clip: ClipSegment, vod_id: str) -> ClipSegment:
    if clip.human_review.status == "approved":
        current_hash = compute_approval_hash(vod_id, clip.start_ms, clip.end_ms, clip.title)
        if clip.human_review.approved_content_hash != current_hash:
            logger.info("Clip %s content changed, invalidating approval", clip.id)
            clip.human_review = HumanReview(
                status="pending",
                reviewed_by=None,
                reviewed_at=None,
                approved_content_hash=None,
            )
            clip.status = "draft"
    return clip

def validate_llm_evaluation(
    analysis: MemeAnalysis,
    window_start_ms: int,
    window_end_ms: int,
    valid_evidence_ids: set[str] | None = None,
) -> tuple[bool, list[str]]:
    errors = []
    
    start_ms = analysis.start_ms
    end_ms = analysis.end_ms
    
    if start_ms is not None and end_ms is not None:
        duration = end_ms - start_ms
        if not (5000 <= duration <= 60000):
            errors.append(f"Clip duration {duration}ms is out of range [5000, 60000]")
        if not (window_start_ms <= start_ms < end_ms <= window_end_ms):
            errors.append(f"Clip range [{start_ms}, {end_ms}] is out of window bounds [{window_start_ms}, {window_end_ms}]")
            
    if (
        analysis.punchline_ms is not None
        and start_ms is not None
        and end_ms is not None
        and not (start_ms <= analysis.punchline_ms < end_ms)
    ):
        errors.append(
            f"Punchline {analysis.punchline_ms}ms is outside clip range [{start_ms}, {end_ms})"
        )
            
    if valid_evidence_ids is not None and hasattr(analysis, "evidence_ids"):
        for eid in analysis.evidence_ids:
            if eid not in valid_evidence_ids:
                errors.append(f"Unknown evidence ID: {eid}")

    return (len(errors) == 0, errors)

def apply_nms_to_clips(clips: list[ClipSegment], iou_threshold: float = 0.5) -> list[ClipSegment]:
    # Sort by (analysis.score if analysis else 0, -start_ms) descending
    def sort_key(c: ClipSegment):
        score = c.analysis.score if c.analysis else 0
        return (score, -c.start_ms)

    sorted_clips = sorted(clips, key=sort_key, reverse=True)
    
    for i, current in enumerate(sorted_clips):
        if current.duplicate_of:
            continue
        for j in range(i + 1, len(sorted_clips)):
            other = sorted_clips[j]
            if other.duplicate_of:
                continue
            iou = _compute_iou(current.start_ms, current.end_ms, other.start_ms, other.end_ms)
            if iou > iou_threshold:
                other.duplicate_of = current.id

    return clips

def _compute_iou(start1: int, end1: int, start2: int, end2: int) -> float:
    inter_start = max(start1, start2)
    inter_end = min(end1, end2)
    inter_len = max(0, inter_end - inter_start)
    
    len1 = max(1, end1 - start1)
    len2 = max(1, end2 - start2)
    union_len = len1 + len2 - inter_len
    
    if union_len <= 0:
        return 0.0
    return inter_len / union_len
