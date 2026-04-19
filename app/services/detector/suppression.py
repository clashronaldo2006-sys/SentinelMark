"""Suppression engine — decides whether a detection should be alerted.

Priority order:
1. Verdict/confidence gating (cheapest — no I/O)
2. Whitelist domain check
3. DB-backed duplicate suppression (prevents re-alerting the same URL)
4. Gemini + CLIP combined logic
"""
from __future__ import annotations

import logging
from typing import Any

logger = logging.getLogger(__name__)

# ---------------------------------------------------------------------------
# Whitelist — extend via config or DB in production
# ---------------------------------------------------------------------------
_WHITELISTED_FRAGMENTS = {
    "youtube.com/c/OfficialChannel",
    "vimeo.com/official",
    "sentinelmark_demo_trusted",
}

# ---------------------------------------------------------------------------
# Public API
# ---------------------------------------------------------------------------

def should_suppress(result: dict[str, Any]) -> tuple[bool, str]:
    """Return (suppressed, reason).

    Checks are cheap-first to avoid unnecessary DB hits.
    """
    from app.core.config import get_settings
    settings = get_settings()

    if not settings.enable_suppression:
        return False, ""

    verdict_info = result.get("verdict", {})
    verdict_label: str = str(verdict_info.get("verdict", "no_match"))
    confidence: float = float(verdict_info.get("confidence", 0.0))

    # 1. Verdict gate
    if verdict_label not in {"partial_match", "strong_match"}:
        return True, "Verdict is no_match"

    # 2. Confidence gate
    if confidence < 0.65:
        return True, f"Confidence {confidence:.3f} below threshold 0.65"

    # 3. Gemini override: Gemini says no_match with high confidence
    gemini_info = verdict_info.get("gemini", {})
    if (
        gemini_info.get("gemini_verdict") == "no_match"
        and float(gemini_info.get("gemini_confidence", 0.0)) > 0.8
    ):
        return True, "Gemini override: false positive"

    # 4. Whitelist check
    url: str = str(result.get("url", "")).lower()
    for fragment in _WHITELISTED_FRAGMENTS:
        if fragment.lower() in url:
            return True, f"Whitelisted source: {fragment}"

    # 5. DB-backed duplicate suppression — skip if same URL already active
    if _is_duplicate(url):
        return True, "Duplicate: alert already active for this URL"

    return False, ""


def _is_duplicate(url: str) -> bool:
    """Return True if an un-suppressed detection for this URL already exists."""
    if not url:
        return False
    try:
        from app.core.database import get_session
        from app.models.models import Detection

        db = get_session()
        try:
            exists = (
                db.query(Detection.id)
                .filter(Detection.url == url, Detection.suppressed.is_(False))
                .first()
            )
            return exists is not None
        finally:
            db.close()
    except Exception as exc:
        logger.warning("Duplicate check failed (non-fatal): %s", exc)
        return False
