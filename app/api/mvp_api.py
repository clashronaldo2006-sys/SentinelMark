#!/usr/bin/env python
"""
SentinelMark MVP API - Standalone version for demo
Works without database dependencies
"""

from __future__ import annotations

import asyncio
import json
import logging
import time
from pathlib import Path
from typing import Dict, List, Any, Optional
from uuid import uuid4

from fastapi import FastAPI, File, Form, HTTPException, UploadFile, status
from fastapi.responses import JSONResponse
from pydantic import BaseModel

from app.services.fingerprint_engine import extract_frames, get_clip_embedding, get_phash_fingerprint, get_batch_embeddings, get_batch_phash_fingerprints
from scripts.demo_faiss_manager import DemoFAISSManager
from app.services.detector.scorer import score

# Configure logging
logging.basicConfig(level=logging.INFO, format='%(asctime)s - %(name)s - %(levelname)s - %(message)s')
logger = logging.getLogger(__name__)

from fastapi.middleware.base import BaseHTTPMiddleware
from starlette.requests import Request

class LoggingMiddleware(BaseHTTPMiddleware):
    """Middleware to log API requests"""

    async def dispatch(self, request: Request, call_next):
        start_time = time.time()

        # Log request
        logger.info(f"Request: {request.method} {request.url.path}")

        # Process request
        response = await call_next(request)

        # Log response
        process_time = time.time() - start_time
        logger.info(f"Response: {response.status_code} - {process_time:.3f}s")

        return response

app = FastAPI(title="SentinelMark MVP API", version="1.0.0")
app.add_middleware(LoggingMiddleware)

# Global FAISS manager instance
faiss_manager = DemoFAISSManager()

# In-memory storage for uploaded assets (demo only)
uploaded_assets: Dict[str, Dict[str, Any]] = {}

class UploadResponse(BaseModel):
    asset_id: str
    filename: str
    status: str
    message: str

class ScanRequest(BaseModel):
    url_or_path: str

class ScanResponse(BaseModel):
    status: str
    similarity_score: float
    matched_file: Optional[str]
    risk_level: str
    processing_time: float
    details: Dict[str, Any]

class HealthResponse(BaseModel):
    status: str
    faiss_indexed: int
    uploaded_assets: int
    version: str

@app.post("/upload", response_model=UploadResponse)
async def upload_video(
    video: UploadFile = File(...),
    asset_name: str = Form(...)
) -> UploadResponse:
    """Upload and index a video asset"""
    try:
        start_time = time.time()

        # Validate inputs
        if not video or not video.filename:
            raise HTTPException(status_code=400, detail="No video file provided")

        if not asset_name or len(asset_name.strip()) == 0:
            raise HTTPException(status_code=400, detail="Asset name is required")

        # Validate file type
        allowed_extensions = {'.mp4', '.avi', '.mov', '.mkv', '.webm'}
        file_ext = Path(video.filename).suffix.lower()
        if file_ext not in allowed_extensions:
            raise HTTPException(
                status_code=400,
                detail=f"Unsupported file format {file_ext}. Allowed: {', '.join(allowed_extensions)}"
            )

        # Validate file size (max 500MB for demo)
        file_size = 0
        content = await video.read()
        file_size = len(content)

        if file_size > 500 * 1024 * 1024:  # 500MB
            raise HTTPException(status_code=400, detail="File too large (max 500MB)")

        if file_size == 0:
            raise HTTPException(status_code=400, detail="Empty file")

        # Reset file pointer
        await video.seek(0)

        # Generate asset ID
        asset_id = str(uuid4())

        # Save file temporarily
        upload_dir = Path("data/uploads")
        upload_dir.mkdir(parents=True, exist_ok=True)
        file_path = upload_dir / f"{asset_id}_{video.filename}"
        with open(file_path, "wb") as f:
            f.write(content)

        logger.info(f"Uploaded file: {file_path} ({file_size} bytes)")

        # Extract frames and compute fingerprints
        frames = extract_frames(str(file_path), interval_sec=1.0)
        if not frames:
            raise HTTPException(status_code=400, detail="Could not extract frames from video")

        logger.info(f"Extracted {len(frames)} frames from {asset_name}")

        # Batch process fingerprints for better performance
        frame_arrays = [f.frame for f in frames]
        embeddings = get_batch_embeddings(frame_arrays)
        phashes = get_batch_phash_fingerprints(frame_arrays)

        # Index in FAISS
        indexed_frames = 0
        for frame_idx, (frame, embedding, phash) in enumerate(zip(frames, embeddings, phashes)):
            try:
                faiss_id = faiss_manager.add_frame(
                    asset_id=asset_id,
                    frame_id=frame_idx,
                    embedding=embedding,
                    phash=phash,
                    timestamp=frame.timestamp
                )
                indexed_frames += 1
            except Exception as e:
                logger.warning(f"Failed to index frame {frame_idx}: {e}")
                continue

        # Store asset metadata
        uploaded_assets[asset_id] = {
            "asset_id": asset_id,
            "name": asset_name,
            "filename": video.filename,
            "file_path": str(file_path),
            "frames_count": len(frames),
            "indexed_frames": indexed_frames,
            "uploaded_at": time.time(),
            "processing_time": time.time() - start_time
        }

        # Save FAISS index
        faiss_manager.save_to_disk()

        processing_time = time.time() - start_time
        logger.info(f"Successfully indexed asset {asset_id} with {indexed_frames} frames in {processing_time:.2f}s")

        return UploadResponse(
            asset_id=asset_id,
            filename=video.filename,
            status="completed",
            message=f"Successfully indexed {indexed_frames} frames"
        )

    except HTTPException:
        raise
    except Exception as e:
        logger.error(f"Upload failed: {e}")
        raise HTTPException(status_code=500, detail=f"Upload failed: {str(e)}")

@app.post("/scan", response_model=ScanResponse)
async def scan_video(request: ScanRequest) -> ScanResponse:
    """Scan a video for piracy against indexed content"""
    try:
        start_time = time.time()

        url_or_path = request.url_or_path

        # For demo, assume it's a local file path
        if not Path(url_or_path).exists():
            raise HTTPException(status_code=400, detail="File not found")

        # Extract frames from target video
        target_frames = extract_frames(url_or_path, interval_sec=1.0)
        if not target_frames:
            raise HTTPException(status_code=400, detail="Could not extract frames from target video")

        logger.info(f"Scanning {len(target_frames)} frames from {url_or_path}")

        # Batch process fingerprints
        target_frame_arrays = [f.frame for f in target_frames]
        target_embeddings = get_batch_embeddings(target_frame_arrays)
        target_phashes = get_batch_phash_fingerprints(target_frame_arrays)

        # Perform detection
        matches = []
        for i, (frame, embedding, phash) in enumerate(zip(target_frames, target_embeddings, target_phashes)):
            try:
                # pHash gate
                if not faiss_manager.phash_matches_any_registered(phash):
                    continue

                # FAISS search
                results = faiss_manager.search_batch([embedding], k=3)
                for result in results[0]:
                    if result.distance < 0.82:  # Similarity threshold
                        matches.append({
                            "frame_idx": i,
                            "timestamp": frame.timestamp,
                            "matched_asset": result.metadata["asset_id"],
                            "matched_frame": result.metadata["frame_id"],
                            "similarity": 1.0 - result.distance,
                            "phash": phash
                        })
            except Exception as e:
                logger.warning(f"Failed to process frame {i}: {e}")
                continue

        # Score the detection
        if matches:
            # Group by matched asset
            asset_matches = {}
            for match in matches:
                asset = match["matched_asset"]
                if asset not in asset_matches:
                    asset_matches[asset] = []
                asset_matches[asset].append(match)

            # Find best match
            best_asset = max(asset_matches.keys(), key=lambda x: len(asset_matches[x]))
            best_matches = asset_matches[best_asset]

            confidence = score(best_matches)["confidence"]

            # Determine risk level
            if confidence > 0.8:
                risk_level = "HIGH"
                match_type = "piracy_detected"
            elif confidence > 0.5:
                risk_level = "MEDIUM"
                match_type = "possible_match"
            else:
                risk_level = "LOW"
                match_type = "no_match"
        else:
            confidence = 0.0
            risk_level = "LOW"
            match_type = "no_match"
            best_asset = None

        processing_time = time.time() - start_time

        # Get asset name if matched
        matched_name = None
        if best_asset and best_asset in uploaded_assets:
            matched_name = uploaded_assets[best_asset]["name"]

        logger.info(f"Scan completed in {processing_time:.2f}s - Confidence: {confidence:.2f}, Risk: {risk_level}")

        return ScanResponse(
            status="completed",
            similarity_score=round(confidence, 3),
            matched_file=matched_name,
            risk_level=risk_level,
            processing_time=round(processing_time, 2),
            details={
                "matched_asset_id": best_asset,
                "total_frames_scanned": len(target_frames),
                "matches_found": len(matches),
                "target_file": url_or_path,
                "match_type": match_type
            }
        )

    except HTTPException:
        raise
    except Exception as e:
        logger.error(f"Scan failed: {e}")
        raise HTTPException(status_code=500, detail=f"Scan failed: {str(e)}")

@app.get("/results")
async def get_results() -> Dict[str, Any]:
    """Get list of uploaded assets and scan results"""
    return {
        "uploaded_assets": list(uploaded_assets.values()),
        "faiss_index_size": faiss_manager.index.ntotal,
        "total_assets": len(uploaded_assets)
    }

@app.get("/health", response_model=HealthResponse)
async def health_check() -> HealthResponse:
    """System health check"""
    return HealthResponse(
        status="healthy",
        faiss_indexed=faiss_manager.index.ntotal,
        uploaded_assets=len(uploaded_assets),
        version="1.0.0"
    )

@app.on_event("startup")
async def startup_event():
    """Load FAISS index on startup"""
    try:
        if faiss_manager.load_from_disk():
            logger.info(f"Loaded FAISS index with {faiss_manager.index.ntotal} vectors")
        else:
            logger.info("No existing FAISS index found, starting fresh")
    except Exception as e:
        logger.warning(f"Failed to load FAISS index: {e}")

@app.on_event("shutdown")
async def shutdown_event():
    """Save FAISS index on shutdown"""
    try:
        faiss_manager.save_to_disk()
        logger.info("FAISS index saved on shutdown")
    except Exception as e:
        logger.error(f"Failed to save FAISS index on shutdown: {e}")

if __name__ == "__main__":
    import uvicorn
    uvicorn.run(app, host="0.0.0.0", port=8000)