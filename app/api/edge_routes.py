"""Edge AI API — model distribution + event ingestion + stats."""
from __future__ import annotations

import json
import logging
from pathlib import Path
from typing import Any

from fastapi import APIRouter, UploadFile, File
from fastapi.responses import FileResponse
from pydantic import BaseModel, Field

from app.core.config import get_settings

logger = logging.getLogger(__name__)
router = APIRouter(prefix="/edge", tags=["edge-ai"])
settings = get_settings()

MODEL_DIR = Path("data/edge_models")
MODEL_DIR.mkdir(parents=True, exist_ok=True)


# ---------------------------------------------------------------------------
# Request / Response schemas
# ---------------------------------------------------------------------------

class EdgeReportRequest(BaseModel):
    device_id: str
    detection_type: str = "screen_recording"  # screen_recording | cam_rip | watermark_absent
    confidence: float = Field(ge=0.0, le=1.0)
    frame_hash: str | None = None
    latitude: float | None = None
    longitude: float | None = None
    device_model: str | None = None
    os_version: str | None = None
    app_version: str | None = None


# ---------------------------------------------------------------------------
# GET /edge/model — download latest TFLite model
# ---------------------------------------------------------------------------

@router.get("/model")
def download_model() -> FileResponse:
    """Serve the latest TFLite screen-detection model to mobile clients."""
    model_path = MODEL_DIR / "screen_detector.tflite"
    if not model_path.exists():
        from fastapi.responses import JSONResponse
        return JSONResponse(
            status_code=404,
            content={"error": "No model available yet. Run scripts/build_tflite_model.py first."},
        )
    return FileResponse(
        model_path,
        media_type="application/octet-stream",
        filename="screen_detector.tflite",
    )


@router.get("/model/metadata")
def model_metadata() -> dict[str, object]:
    """Return model version and size so the app can decide whether to download."""
    model_path = MODEL_DIR / "screen_detector.tflite"
    if not model_path.exists():
        return {"available": False}
    import hashlib
    content = model_path.read_bytes()
    return {
        "available": True,
        "size_bytes": len(content),
        "sha256": hashlib.sha256(content).hexdigest()[:16],
        "model_name": "screen_detector_mobilenetv2",
        "input_shape": [1, 224, 224, 3],
        "labels": ["no_screen", "screen_detected"],
    }


# ---------------------------------------------------------------------------
# POST /edge/report — receive a detection event from a mobile device
# ---------------------------------------------------------------------------

@router.post("/report")
def report_edge_event(body: EdgeReportRequest) -> dict[str, Any]:
    """Ingest a detection event from the Edge AI agent."""
    from app.core.database import get_session
    from app.models.models import EdgeEvent

    db = get_session()
    try:
        event = EdgeEvent(
            device_id=body.device_id,
            detection_type=body.detection_type,
            confidence=body.confidence,
            frame_hash=body.frame_hash,
            latitude=body.latitude,
            longitude=body.longitude,
            device_model=body.device_model,
            os_version=body.os_version,
            app_version=body.app_version,
        )
        db.add(event)
        db.commit()
        db.refresh(event)

        logger.info(
            "Edge event received",
            extra={
                "device_id": body.device_id,
                "detection_type": body.detection_type,
                "confidence": body.confidence,
            },
        )

        # Broadcast via Redis for WebSocket push
        _broadcast_edge_event(event)

        return {
            "id": event.id,
            "status": "recorded",
            "detection_type": event.detection_type,
            "confidence": event.confidence,
        }
    finally:
        db.close()


# ---------------------------------------------------------------------------
# GET /edge/events — recent edge events for dashboard
# ---------------------------------------------------------------------------

@router.get("/events")
def recent_edge_events(limit: int = 50) -> dict[str, Any]:
    from app.core.database import get_session
    from app.models.models import EdgeEvent

    db = get_session()
    try:
        rows = (
            db.query(EdgeEvent)
            .order_by(EdgeEvent.created_at.desc())
            .limit(limit)
            .all()
        )
        return {
            "events": [
                {
                    "id": r.id,
                    "device_id": r.device_id,
                    "detection_type": r.detection_type,
                    "confidence": r.confidence,
                    "frame_hash": r.frame_hash,
                    "latitude": r.latitude,
                    "longitude": r.longitude,
                    "device_model": r.device_model,
                    "created_at": r.created_at.isoformat(),
                }
                for r in rows
            ]
        }
    finally:
        db.close()


# ---------------------------------------------------------------------------
# GET /edge/stats — aggregate stats
# ---------------------------------------------------------------------------

@router.get("/stats")
def edge_stats() -> dict[str, Any]:
    from app.core.database import get_session
    from app.models.models import EdgeEvent
    from sqlalchemy import func

    db = get_session()
    try:
        total = db.query(func.count(EdgeEvent.id)).scalar() or 0
        unique_devices = db.query(func.count(func.distinct(EdgeEvent.device_id))).scalar() or 0
        avg_confidence = db.query(func.avg(EdgeEvent.confidence)).scalar() or 0.0
        high_confidence = (
            db.query(func.count(EdgeEvent.id))
            .filter(EdgeEvent.confidence >= 0.8)
            .scalar()
            or 0
        )
        return {
            "total_events": total,
            "unique_devices": unique_devices,
            "avg_confidence": round(float(avg_confidence), 4),
            "high_confidence_events": high_confidence,
        }
    finally:
        db.close()


# ---------------------------------------------------------------------------
# Helpers
# ---------------------------------------------------------------------------

def _broadcast_edge_event(event) -> None:
    """Push to Redis pub/sub for WebSocket broadcast."""
    try:
        import redis
        r = redis.Redis.from_url(settings.redis_url)
        payload = json.dumps({
            "type": "edge_event",
            "id": event.id,
            "device_id": event.device_id,
            "detection_type": event.detection_type,
            "confidence": event.confidence,
            "device_model": event.device_model,
            "created_at": event.created_at.isoformat(),
        })
        r.publish("sentinelmark_alerts", payload)
    except Exception as exc:
        logger.warning("Edge event Redis broadcast failed: %s", exc)
