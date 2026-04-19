"""Celery tasks for asset processing and detection."""
from __future__ import annotations

import logging

from app.core.celery_app import celery_app
from app.core.database import get_session
from app.models.models import Asset
from app.services.alerts.publisher import publish_violation
from app.services.detector.pipeline import detect_url
from app.services.detector.registry import record_detection
from app.services.detector.suppression import should_suppress
from app.services.pipeline_service import process_asset

logger = logging.getLogger(__name__)


@celery_app.task(name="sentinelmark.process_asset", bind=True)
def process_asset_task(self, asset_id: int, interval_sec: float | None = None) -> dict[str, object]:
    db = get_session()
    try:
        asset = db.get(Asset, asset_id)
        if asset is not None:
            asset.processing_task_id = self.request.id
            asset.status = "queued"
            db.commit()
    finally:
        db.close()

    return process_asset(asset_id=asset_id, interval_sec=interval_sec)


@celery_app.task(
    name="sentinelmark.fingerprint_candidate",
    bind=True,
    max_retries=2,
    default_retry_delay=30,
)
def fingerprint_candidate(self, payload: str) -> dict[str, object]:
    """Download, fingerprint, verify, and alert on a candidate URL."""
    url = (
        payload
        if payload.startswith(("http://", "https://"))
        else f"https://youtube.com/watch?v={payload}"
    )

    try:
        result = detect_url(url)
    except Exception as exc:
        logger.error("detect_url failed for %s: %s", url, exc, exc_info=True)
        try:
            raise self.retry(exc=exc)
        except self.MaxRetriesExceededError:
            return {"url": url, "error": str(exc), "verdict": {"verdict": "error"}}

    suppressed, reason = should_suppress(result)
    record_detection(result, suppressed=suppressed, suppression_reason=reason)

    if not suppressed:
        verdict_label = result.get("verdict", {}).get("verdict")
        if verdict_label in {"partial_match", "strong_match"}:
            event = publish_violation(result)
            logger.info(
                "Violation published",
                extra={"url": url, "verdict": verdict_label, "event_id": event.get("id")},
            )

    return result
