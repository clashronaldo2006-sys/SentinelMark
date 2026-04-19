from __future__ import annotations

import cv2
import tempfile
import time
import logging
from pathlib import Path

from app.core.database import get_session
from app.models.models import Asset, AssetFrame, Organization
from app.services.blockchain_anchor import BlockchainAnchor
from app.services.faiss_manager import faiss_manager
from app.services.fingerprint_engine import extract_frames, get_clip_embedding, get_embedding_dimension, get_phash
from app.services.storage import LocalStorage
from app.services.blockchain_payload import build_payload

logger = logging.getLogger(__name__)
anchor = BlockchainAnchor()
storage_service = LocalStorage()


def get_or_create_organization(name: str | None, db) -> Organization | None:
    if not name:
        return None

    organization = db.query(Organization).filter(Organization.name == name).one_or_none()
    if organization is None:
        organization = Organization(name=name)
        db.add(organization)
        db.flush()
    return organization


def populate_asset_metadata(asset: Asset) -> None:
    capture = cv2.VideoCapture(asset.storage_path)
    if not capture.isOpened():
        return
    fps = capture.get(cv2.CAP_PROP_FPS) or 0
    frame_count = capture.get(cv2.CAP_PROP_FRAME_COUNT) or 0
    capture.release()
    if fps > 0 and frame_count > 0:
        asset.duration_sec = float(frame_count / fps)


def process_asset(asset_id: int, interval_sec: float | None = None) -> dict[str, object]:
    db = get_session()
    start_time = time.time()
    logger.info("Starting processing for asset", extra={"asset_id": asset_id, "stage": "start"})
    
    try:
        asset = db.get(Asset, asset_id)
        if asset is None:
            raise ValueError(f"Asset {asset_id} not found")

        asset.status = "processing"
        asset.processing_error = None
        db.commit()

        populate_asset_metadata(asset)
        
        extract_start = time.time()
        frames = extract_frames(asset.storage_path, interval_sec=interval_sec)
        logger.info("Extracted frames", extra={"asset_id": asset_id, "stage": "extract", "duration": time.time() - extract_start})

        for existing in list(asset.frames):
            db.delete(existing)
        db.flush()

        embeddings_list = []
        embed_start = time.time()

        for extracted in frames:
            embedding = get_clip_embedding(extracted.frame)
            if hasattr(embedding, 'tolist'):
                embeddings_list.append(embedding.tolist()[0] if len(embedding.shape) > 1 else embedding.tolist())
            else:
                embeddings_list.append(embedding)
            frame_hash = get_phash(extracted.frame)
            faiss_id = faiss_manager.add(embedding, metadata_id=asset.id)
            
            with tempfile.NamedTemporaryFile(suffix=".jpg", delete=False) as tmp_file:
                cv2.imwrite(tmp_file.name, extracted.frame)
                tmp_path = tmp_file.name
                
            dest_path = f"asset_{asset.id}/{extracted.timestamp:010.3f}.jpg".replace(".", "_")[:-4] + ".jpg"
            frame_uri = storage_service.upload(tmp_path, dest_path)
            Path(tmp_path).unlink(missing_ok=True)
            
            db.add(
                AssetFrame(
                    asset_id=asset.id,
                    timestamp=extracted.timestamp,
                    phash=frame_hash,
                    faiss_id=faiss_id,
                    frame_path=frame_uri,
                )
            )

        logger.info("Embedded and stored frames", extra={"asset_id": asset_id, "stage": "embed_and_store", "duration": time.time() - embed_start})
        
        anchor_start = time.time()
        payload = build_payload(asset, sample_embeddings=embeddings_list[:10], metadata={"interval_sec": interval_sec})
        receipt = anchor.anchor_payload(payload)
        logger.info("Anchored payload", extra={"asset_id": asset_id, "stage": "anchor", "duration": time.time() - anchor_start})
        
        asset.blockchain_payload_hash = receipt.payload_hash
        asset.blockchain_tx_hash = receipt.tx_hash
        asset.status = "completed"
        from datetime import datetime
        asset.completed_at = datetime.utcnow()
        db.commit()
        db.refresh(asset)

        return {
            "asset_id": asset.id,
            "frame_count": len(frames),
            "status": asset.status,
            "blockchain_payload_hash": asset.blockchain_payload_hash,
            "blockchain_tx_hash": asset.blockchain_tx_hash,
            "frames_storage_provider": "local",
            "blockchain_explorer_url": receipt.explorer_url,
        }
    except Exception as exc:
        db.rollback()
        logger.error(f"Processing failed: {exc}", exc_info=True, extra={"asset_id": asset_id, "stage": "error"})
        asset = db.get(Asset, asset_id)
        if asset is not None:
            asset.status = "failed"
            asset.processing_error = str(exc)[:500]
            db.commit()
        raise
    finally:
        db.close()
