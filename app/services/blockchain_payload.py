from __future__ import annotations

import hashlib
import json
from datetime import datetime
from typing import Any


def build_payload(asset: Any, sample_embeddings: list[list[float]], metadata: dict[str, Any] | None = None) -> dict[str, Any]:
    metadata = metadata or {}
    
    embeddings_str = json.dumps(sample_embeddings, separators=(",", ":"))
    sample_embeddings_hash = hashlib.sha256(embeddings_str.encode("utf-8")).hexdigest()

    created_at_iso = None
    if getattr(asset, "created_at", None):
        if isinstance(asset.created_at, datetime):
            created_at_iso = asset.created_at.isoformat()
        else:
            created_at_iso = str(asset.created_at)

    payload = {
        "asset_id": getattr(asset, "id", None),
        "frame_count": len(getattr(asset, "frames", [])) if hasattr(asset, "frames") else 0,
        "sample_embeddings_hash": sample_embeddings_hash,
        "created_at": created_at_iso,
        "metadata": metadata,
    }
    return payload
