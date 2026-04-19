from __future__ import annotations

from collections import deque
from copy import deepcopy
from threading import Lock
from typing import Any


_results: deque[dict[str, object]] = deque(maxlen=200)
_lock = Lock()


def record_detection(result: dict[str, object], suppressed: bool = False, suppression_reason: str = "") -> dict[str, Any]:
    from app.core.database import get_session
    from app.models.models import Detection
    
    db = get_session()
    try:
        verdict_info = result.get("verdict", {})
        gemini_info = verdict_info.get("gemini", {})
        
        detection = Detection(
            asset_id=result.get("asset_id"),
            url=str(result.get("url", "")),
            verdict=str(verdict_info.get("verdict", "no_match")),
            confidence=float(verdict_info.get("confidence", 0.0)),
            similarity=float(verdict_info.get("avg_similarity", 0.0)),
            gemini_verdict=gemini_info.get("gemini_verdict"),
            gemini_confidence=gemini_info.get("gemini_confidence"),
            suppressed=suppressed,
            suppression_reason=suppression_reason
        )
        db.add(detection)
        db.commit()
        db.refresh(detection)
        
        # Keep in memory queue for quick UI access if needed
        with _lock:
            _results.appendleft(deepcopy(result))
            
        return {
            "id": detection.id,
            "suppressed": suppressed
        }
    finally:
        db.close()

def get_recent_detections(limit: int = 50) -> list[dict[str, object]]:
    from app.core.database import get_session
    from app.models.models import Detection
    
    db = get_session()
    try:
        detections = db.query(Detection).order_by(Detection.created_at.desc()).limit(limit).all()
        return [
            {
                "id": d.id,
                "asset_id": d.asset_id,
                "url": d.url,
                "verdict": d.verdict,
                "confidence": d.confidence,
                "similarity": d.similarity,
                "gemini_verdict": d.gemini_verdict,
                "gemini_confidence": d.gemini_confidence,
                "suppressed": d.suppressed,
                "suppression_reason": d.suppression_reason,
                "created_at": d.created_at.isoformat()
            }
            for d in detections
        ]
    finally:
        db.close()
