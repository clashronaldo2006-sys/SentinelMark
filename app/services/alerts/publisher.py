"""Alert publisher — write violations to DB and push to Redis pub/sub."""
from __future__ import annotations

import json
import logging
from collections import deque
from copy import deepcopy
from datetime import UTC, datetime
from threading import Lock
from typing import Any

logger = logging.getLogger(__name__)

_violations: deque[dict[str, object]] = deque(maxlen=200)
_lock = Lock()


def publish_violation(result: dict[str, object]) -> dict[str, Any]:
    """Persist to Violation table, push to Redis, cache in memory."""
    verdict = result.get("verdict", {})
    gemini = verdict.get("gemini", {})

    event: dict[str, Any] = {
        "asset_id": result.get("asset_id"),
        "video_url": result.get("url"),
        "similarity": verdict.get("avg_similarity"),
        "confidence": verdict.get("confidence"),
        "severity": verdict.get("verdict"),
        "matches": verdict.get("matches"),
        "gemini_verdict": gemini.get("gemini_verdict"),
        "gemini_confidence": gemini.get("gemini_confidence"),
        "timestamp": datetime.now(UTC).isoformat(),
    }

    # --- DB persistence ---
    violation_id: int | None = None
    try:
        from app.core.database import get_session
        from app.models.models import Violation

        db = get_session()
        try:
            v = Violation(
                asset_id=event["asset_id"],
                video_url=str(event["video_url"] or ""),
                similarity_score=float(event["similarity"] or 0.0),
                gemini_confidence=event["gemini_confidence"],
                verdict=str(event["severity"] or "unknown"),
                severity=str(event["severity"] or "unknown"),
            )
            db.add(v)
            db.commit()
            db.refresh(v)
            violation_id = v.id
            event["id"] = violation_id
        finally:
            db.close()
    except Exception as exc:
        logger.error("Failed to persist Violation: %s", exc)

    # --- Memory cache ---
    with _lock:
        _violations.appendleft(deepcopy(event))

    # --- Redis pub/sub ---
    try:
        import redis
        from app.core.config import get_settings
        r = redis.Redis.from_url(get_settings().redis_url)
        r.publish("sentinelmark_alerts", json.dumps(event, default=str))
    except Exception as exc:
        logger.warning("Redis publish failed (non-fatal): %s", exc)

    return event


def get_recent_violations(limit: int = 50) -> list[dict[str, object]]:
    """Fetch recent violations from DB (falls back to memory cache)."""
    try:
        from app.core.database import get_session
        from app.models.models import Violation

        db = get_session()
        try:
            rows = (
                db.query(Violation)
                .filter(Violation.resolved.is_(False))
                .order_by(Violation.created_at.desc())
                .limit(limit)
                .all()
            )
            return [
                {
                    "id": r.id,
                    "asset_id": r.asset_id,
                    "video_url": r.video_url,
                    "similarity": r.similarity_score,
                    "confidence": r.verdict,
                    "severity": r.severity,
                    "gemini_confidence": r.gemini_confidence,
                    "timestamp": r.created_at.isoformat(),
                }
                for r in rows
            ]
        finally:
            db.close()
    except Exception as exc:
        logger.warning("DB violation fetch failed, using memory cache: %s", exc)
        with _lock:
            return list(list(_violations)[:limit])
