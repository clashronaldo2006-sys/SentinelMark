from __future__ import annotations

from typing import Any

import numpy as np

from app.services.faiss_manager import faiss_manager
from app.services.fingerprint_engine import get_clip_embedding, get_phash


PHASH_HAMMING_THRESH = 12
CLIP_SIM_THRESH = 0.82
BATCH_SIZE = 16


def _batch(items: list[tuple[float, np.ndarray]], size: int):
    for index in range(0, len(items), size):
        yield items[index : index + size]


def phash_gate(frames: list[np.ndarray], timestamps: list[float]) -> list[tuple[float, np.ndarray, str]]:
    """Return only frames that pass the coarse pHash filter."""

    passed: list[tuple[float, np.ndarray, str]] = []
    for timestamp, frame in zip(timestamps, frames, strict=False):
        frame_hash = get_phash(frame)
        if faiss_manager.phash_matches_any_registered(frame_hash, hamming_thresh=PHASH_HAMMING_THRESH):
            passed.append((timestamp, frame, frame_hash))
    return passed


def clip_match(frames: list[np.ndarray], timestamps: list[float]) -> list[dict[str, Any]]:
    """Run CLIP embedding and FAISS similarity search in batches."""

    results: list[dict[str, Any]] = []
    paired = list(zip(timestamps, frames, strict=False))
    for chunk in _batch(paired, BATCH_SIZE):
        embeddings = [get_clip_embedding(frame) for _, frame in chunk]
        hits = faiss_manager.search_batch(embeddings, k=5, threshold=CLIP_SIM_THRESH)
        for (timestamp, frame), hit_list in zip(chunk, hits, strict=False):
            for hit in hit_list:
                results.append(
                    {
                        "timestamp": timestamp,
                        "asset_id": int(hit["asset_id"]),
                        "faiss_id": int(hit["faiss_id"]),
                        "similarity": float(hit["similarity"]),
                        "suspect_frame": frame,
                    }
                )
    return results


def match_video(frames: list[np.ndarray], timestamps: list[float]) -> list[dict[str, Any]]:
    gated = phash_gate(frames, timestamps)
    if not gated:
        return []
    gated_timestamps, gated_frames, _ = zip(*gated, strict=False)
    return clip_match(list(gated_frames), list(gated_timestamps))
