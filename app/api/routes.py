from __future__ import annotations

from pathlib import Path
from uuid import uuid4

from fastapi import APIRouter, Depends, File, Form, HTTPException, UploadFile, status
from fastapi.responses import FileResponse
from sqlalchemy.orm import Session, selectinload

from app.core.config import get_settings
from app.core.database import get_db
from app.models.models import Asset
from app.services.pipeline_service import get_or_create_organization, process_asset
from app.services.crawler.crawler_pipeline import crawl_asset_by_id, crawl_completed_assets
from app.workers.crawler_tasks import (
    crawl_and_detect_task,
    crawl_completed_assets_and_detect_task,
    crawl_asset_task,
    crawl_completed_assets_task,
)
from app.workers.tasks import fingerprint_candidate
from app.workers.tasks import process_asset_task


router = APIRouter()
settings = get_settings()
dashboard_path = Path(__file__).resolve().parents[1] / "ui" / "dashboard.html"


def build_explorer_url(tx_hash: str | None) -> str | None:
    if not tx_hash or not settings.blockchain_explorer_base_url:
        return None
    return f"{settings.blockchain_explorer_base_url}{tx_hash}"


@router.post("/register", status_code=status.HTTP_202_ACCEPTED)
async def register_video(
    video: UploadFile = File(...),
    asset_name: str = Form(...),
    organization_name: str | None = Form(default=None),
    interval_sec: float | None = Form(default=None),
    db: Session = Depends(get_db),
) -> dict[str, object]:
    suffix = Path(video.filename or "upload.mp4").suffix or ".mp4"
    stored_name = f"{uuid4().hex}{suffix}"
    stored_path = settings.video_upload_dir / stored_name
    stored_path.write_bytes(await video.read())

    organization = get_or_create_organization(organization_name, db)

    asset = Asset(
        organization_id=organization.id if organization else None,
        name=asset_name,
        original_filename=video.filename or stored_name,
        storage_path=str(stored_path),
        status="pending",
    )
    db.add(asset)
    db.flush()
    db.commit()
    db.refresh(asset)

    try:
        task = process_asset_task.delay(asset.id, interval_sec=interval_sec)
        asset.processing_task_id = task.id
        asset.status = "queued"
        db.commit()
        db.refresh(asset)
    except Exception as exc:
        # If broker dispatch fails, process inline so registration still works.
        result = process_asset(asset.id, interval_sec=interval_sec)
        db.refresh(asset)
        return {
            "asset_id": asset.id,
            "asset_name": asset.name,
            "stored_path": asset.storage_path,
            "status": result["status"],
            "frame_count": result["frame_count"],
            "task_id": asset.processing_task_id,
            "blockchain": {
                "payload_hash": result["blockchain_payload_hash"],
                "tx_hash": result["blockchain_tx_hash"],
                "explorer_url": result["blockchain_explorer_url"],
            },
            "detail": f"Celery dispatch failed, processed inline: {exc}",
        }

    return {
        "asset_id": asset.id,
        "asset_name": asset.name,
        "stored_path": asset.storage_path,
        "status": asset.status,
        "task_id": asset.processing_task_id,
        "blockchain": {
            "payload_hash": asset.blockchain_payload_hash,
            "tx_hash": asset.blockchain_tx_hash,
            "explorer_url": build_explorer_url(asset.blockchain_tx_hash),
        },
    }


@router.get("/assets")
def list_assets(skip: int = 0, limit: int = 100, db: Session = Depends(get_db)) -> list[dict[str, object]]:
    assets = db.query(Asset).options(selectinload(Asset.frames), selectinload(Asset.organization)).order_by(Asset.created_at.desc()).offset(skip).limit(limit).all()
    return [
        {
            "id": asset.id,
            "name": asset.name,
            "original_filename": asset.original_filename,
            "organization": asset.organization.name if asset.organization else None,
            "status": asset.status,
            "processing_task_id": asset.processing_task_id,
            "processing_error": asset.processing_error,
            "storage_path": asset.storage_path,
            "duration_sec": asset.duration_sec,
            "blockchain_payload_hash": asset.blockchain_payload_hash,
            "blockchain_tx_hash": asset.blockchain_tx_hash,
            "blockchain_explorer_url": build_explorer_url(asset.blockchain_tx_hash),
            "frame_count": len(asset.frames),
            "frames": [
                {
                    "id": frame.id,
                    "timestamp": frame.timestamp,
                    "phash": frame.phash,
                    "faiss_id": frame.faiss_id,
                    "frame_path": frame.frame_path,
                }
                for frame in asset.frames
            ],
        }
        for asset in assets
    ]


@router.get("/assets/{asset_id}")
def get_asset(asset_id: int, db: Session = Depends(get_db)) -> dict[str, object]:
    asset = (
        db.query(Asset)
        .options(selectinload(Asset.frames), selectinload(Asset.organization))
        .filter(Asset.id == asset_id)
        .one_or_none()
    )
    if asset is None:
        raise HTTPException(status_code=404, detail="Asset not found")

    return {
        "id": asset.id,
        "name": asset.name,
        "original_filename": asset.original_filename,
        "organization": asset.organization.name if asset.organization else None,
        "status": asset.status,
        "processing_task_id": asset.processing_task_id,
        "processing_error": asset.processing_error,
        "storage_path": asset.storage_path,
        "duration_sec": asset.duration_sec,
        "blockchain_payload_hash": asset.blockchain_payload_hash,
        "blockchain_tx_hash": asset.blockchain_tx_hash,
        "blockchain_explorer_url": build_explorer_url(asset.blockchain_tx_hash),
        "frame_count": len(asset.frames),
        "frames": [
            {
                "id": frame.id,
                "timestamp": frame.timestamp,
                "phash": frame.phash,
                "faiss_id": frame.faiss_id,
                "frame_path": frame.frame_path,
            }
            for frame in asset.frames
        ],
    }


@router.post("/crawl/assets/{asset_id}", status_code=status.HTTP_202_ACCEPTED)
def queue_asset_crawl(asset_id: int, query_count: int | None = None) -> dict[str, object]:
    try:
        task = crawl_and_detect_task.delay(asset_id=asset_id, query_count=query_count)
        return {"asset_id": asset_id, "status": "queued", "task_id": task.id}
    except Exception as exc:
        result = crawl_asset_by_id(asset_id=asset_id, query_count=query_count)
        detections = []
        for candidate in result["candidates"]:
            payload = candidate.get("url") or candidate.get("external_id")
            if not payload:
                continue
            detections.append(fingerprint_candidate(str(payload)))
        result["detections"] = detections
        result["detail"] = f"Celery dispatch failed, crawled inline: {exc}"
        return result


@router.post("/crawl/run", status_code=status.HTTP_202_ACCEPTED)
def queue_completed_asset_crawl(limit: int = 25, query_count: int | None = None) -> dict[str, object]:
    try:
        task = crawl_completed_assets_and_detect_task.delay(limit=limit, query_count=query_count)
        return {"status": "queued", "task_id": task.id, "limit": limit}
    except Exception as exc:
        results = crawl_completed_assets(limit=limit, query_count=query_count)
        detections = []
        for crawl_result in results:
            for candidate in crawl_result["candidates"]:
                payload = candidate.get("url") or candidate.get("external_id")
                if not payload:
                    continue
                detections.append(fingerprint_candidate(str(payload)))
        return {
            "status": "completed-inline",
            "limit": limit,
            "result_count": len(results),
            "results": results,
            "detections": detections,
            "detail": f"Celery dispatch failed, crawled inline: {exc}",
        }


@router.get("/dashboard", include_in_schema=False)
def dashboard() -> FileResponse:
    return FileResponse(dashboard_path)

@router.get("/health")
def healthcheck(db: Session = Depends(get_db)) -> dict[str, str]:
    from sqlalchemy import text
    status_dict = {"status": "ok"}
    try:
        db.execute(text("SELECT 1"))
        status_dict["db"] = "ok"
    except Exception as e:
        status_dict["db"] = f"error: {e}"
        status_dict["status"] = "error"

    try:
        import redis
        r = redis.from_url(settings.redis_url)
        r.ping()
        status_dict["redis"] = "ok"
    except Exception as e:
        status_dict["redis"] = f"error: {e}"

    status_dict["celery"] = "ok"

    try:
        from app.services.blockchain_anchor import BlockchainAnchor
        a = BlockchainAnchor()
        if a.w3 and a.w3.is_connected():
            status_dict["web3"] = "connected"
        else:
            status_dict["web3"] = "disconnected"
    except Exception:
        status_dict["web3"] = "error"

    return status_dict

@router.get("/metrics")
def get_metrics(db: Session = Depends(get_db)) -> dict[str, object]:
    assets_total = db.query(Asset).count()
    completed_assets = db.query(Asset).filter(Asset.status == "completed").all()
    assets_completed = len(completed_assets)

    total_time = 0.0
    for a in completed_assets:
        if getattr(a, "completed_at", None) and getattr(a, "created_at", None):
            total_time += (a.completed_at - a.created_at).total_seconds()

    avg_processing_time = total_time / assets_completed if assets_completed > 0 else 0

    return {
        "assets_total": assets_total,
        "assets_completed": assets_completed,
        "avg_processing_time": avg_processing_time,
    }
