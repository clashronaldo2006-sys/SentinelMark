"""Detection API routes — REST + WebSocket real-time alert push."""
from __future__ import annotations

import asyncio
import json
import logging

import redis.asyncio as aioredis
from fastapi import APIRouter, WebSocket, WebSocketDisconnect
from fastapi import Request

from app.core.config import get_settings
from app.services.alerts.publisher import get_recent_violations
from app.services.detector.registry import get_recent_detections
from app.workers.tasks import fingerprint_candidate

logger = logging.getLogger(__name__)
router = APIRouter(prefix="/detect", tags=["detection"])
settings = get_settings()


# ---------------------------------------------------------------------------
# WebSocket Connection Manager
# ---------------------------------------------------------------------------

class ConnectionManager:
    def __init__(self) -> None:
        self.active: list[WebSocket] = []

    async def connect(self, ws: WebSocket) -> None:
        await ws.accept()
        self.active.append(ws)
        logger.info("WS client connected. Total: %d", len(self.active))

    def disconnect(self, ws: WebSocket) -> None:
        self.active = [c for c in self.active if c is not ws]
        logger.info("WS client disconnected. Total: %d", len(self.active))

    async def broadcast(self, message: dict) -> None:
        dead: list[WebSocket] = []
        for ws in list(self.active):
            try:
                await ws.send_json(message)
            except Exception:
                dead.append(ws)
        for ws in dead:
            self.disconnect(ws)


manager = ConnectionManager()


# ---------------------------------------------------------------------------
# Redis → WebSocket bridge (background task, auto-reconnect)
# ---------------------------------------------------------------------------

async def _redis_listener() -> None:
    """Subscribe to sentinelmark_alerts and broadcast to all WS clients."""
    backoff = 1
    while True:
        try:
            client = aioredis.from_url(settings.redis_url, decode_responses=True)
            pubsub = client.pubsub()
            await pubsub.subscribe("sentinelmark_alerts")
            logger.info("Redis pub/sub listener started.")
            backoff = 1  # reset on success

            async for message in pubsub.listen():
                if message and message.get("type") == "message":
                    try:
                        data = json.loads(message["data"])
                        await manager.broadcast(data)
                    except json.JSONDecodeError:
                        pass

        except Exception as exc:
            logger.warning("Redis listener error (%s), retrying in %ds…", exc, backoff)
            await asyncio.sleep(backoff)
            backoff = min(backoff * 2, 30)


# Use lifespan-compatible startup via router on_event (FastAPI < 0.95 compat)
@router.on_event("startup")
async def _start_redis_listener() -> None:
    asyncio.create_task(_redis_listener())


# ---------------------------------------------------------------------------
# WebSocket endpoint
# ---------------------------------------------------------------------------

@router.websocket("/ws")
async def ws_endpoint(websocket: WebSocket) -> None:
    await manager.connect(websocket)
    try:
        while True:
            # Keep connection alive; client pings/sends are ignored
            await websocket.receive_text()
    except WebSocketDisconnect:
        manager.disconnect(websocket)
    except Exception:
        manager.disconnect(websocket)


# ---------------------------------------------------------------------------
# REST endpoints
# ---------------------------------------------------------------------------

@router.post("/")
def detect(body: dict[str, str]) -> dict[str, object]:
    url = body.get("url", "").strip()
    if not url:
        return {"error": "url is required"}
    try:
        job = fingerprint_candidate.delay(url)
        return {"task_id": job.id, "status": "queued", "url": url}
    except Exception as exc:
        logger.warning("Celery unavailable, running inline: %s", exc)
        result = fingerprint_candidate(url)
        return {"status": "completed-inline", "detail": str(exc), "result": result}


@router.get("/results")
def detection_results(limit: int = 50) -> dict[str, object]:
    return {"results": get_recent_detections(limit=limit)}


@router.get("/alerts")
def detection_alerts(limit: int = 50) -> dict[str, object]:
    return {"alerts": get_recent_violations(limit=limit)}


@router.get("/stats")
def detection_stats() -> dict[str, object]:
    """Quick stats for the dashboard header."""
    try:
        from app.core.database import get_session
        from app.models.models import Detection, Violation

        db = get_session()
        try:
            total = db.query(Detection.id).count()
            suppressed = db.query(Detection.id).filter(Detection.suppressed.is_(True)).count()
            violations = db.query(Violation.id).filter(Violation.resolved.is_(False)).count()
        finally:
            db.close()
        return {
            "total_detections": total,
            "suppressed": suppressed,
            "active_violations": violations,
            "completion_rate": round((total - suppressed) / max(total, 1), 3),
        }
    except Exception as exc:
        logger.error("Stats query failed: %s", exc)
        return {"total_detections": 0, "suppressed": 0, "active_violations": 0, "completion_rate": 0}
