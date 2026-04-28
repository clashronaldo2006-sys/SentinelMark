#!/usr/bin/env python
"""
Demo FAISS Manager - Standalone version for piracy detection demo
Works without database dependencies
"""

import json
import threading
from dataclasses import dataclass
from pathlib import Path
from typing import Dict, List, Any, Optional
import logging

import imagehash
import numpy as np

logger = logging.getLogger(__name__)

try:
    import faiss
except ImportError as exc:
    raise RuntimeError("faiss is required for FAISSManager") from exc


@dataclass(slots=True)
class SearchResult:
    faiss_id: int
    metadata: Dict[str, Any]
    distance: float


class DemoFAISSManager:
    def __init__(self, dimension: int = 768, use_gpu: bool = False):
        self.dimension = dimension
        self._index = faiss.IndexFlatIP(dimension)
        self._gpu_enabled = False
        self._gpu_resources = None
        self._lock = threading.Lock()

        # In-memory metadata storage (instead of database)
        self._metadata: Dict[int, Dict[str, Any]] = {}
        self._phash_store: List[str] = []  # Store phashes for demo

        self.index_path = Path("data/faiss_index")
        self.index_path.mkdir(parents=True, exist_ok=True)

        # Try to load existing index on initialization
        self.load_from_disk()

        if use_gpu and hasattr(faiss, "StandardGpuResources"):
            try:
                self._gpu_resources = faiss.StandardGpuResources()
                self._index = faiss.index_cpu_to_gpu(self._gpu_resources, 0, self._index)
                self._gpu_enabled = True
            except Exception:
                self._gpu_enabled = False

    @property
    def index(self):
        return self._index

    @property
    def is_empty(self) -> bool:
        """Check if the index is empty."""
        with self._lock:
            return self._index.ntotal == 0

    def get_index_size(self) -> int:
        """Get the current size of the index."""
        with self._lock:
            return self._index.ntotal

    def add_frame(
        self,
        asset_id: str,
        frame_id: int,
        embedding: np.ndarray,
        phash: str,
        timestamp: float
    ) -> int:
        """Add a frame embedding to the index"""
        with self._lock:
            # Normalize embedding for cosine similarity
            normalized_embedding = embedding / np.linalg.norm(embedding)

            # Add to FAISS index
            self._index.add(normalized_embedding.reshape(1, -1))

            # Store metadata
            faiss_id = self._index.ntotal - 1
            self._metadata[faiss_id] = {
                "asset_id": asset_id,
                "frame_id": frame_id,
                "timestamp": timestamp,
                "phash": phash
            }

            # Store phash for quick lookup
            self._phash_store.append(phash)

            # Auto-save periodically
            if faiss_id % 50 == 0:
                self.save_to_disk()

            logger.debug(f"Added frame {frame_id} from asset {asset_id} to FAISS index (id: {faiss_id})")
            return faiss_id

    def search_batch(self, query_embeddings: List[np.ndarray], k: int = 5) -> List[List[SearchResult]]:
        """Search for similar embeddings"""
        if not query_embeddings:
            return []

        # Check if index is empty
        if self.is_empty:
            logger.warning("FAISS index is empty, no search possible")
            return [[] for _ in query_embeddings]

        # Normalize query embeddings
        normalized_queries = []
        for emb in query_embeddings:
            normalized = emb / np.linalg.norm(emb)
            normalized_queries.append(normalized)

        query_matrix = np.array(normalized_queries, dtype=np.float32)

        with self._lock:
            distances, indices = self._index.search(query_matrix, k)

        results = []
        for query_idx in range(len(query_embeddings)):
            query_results = []
            for rank in range(k):
                faiss_id = int(indices[query_idx, rank])
                distance = float(distances[query_idx, rank])

                if faiss_id == -1:  # No more results
                    break

                metadata = self._metadata.get(faiss_id, {})
                query_results.append(SearchResult(
                    faiss_id=faiss_id,
                    metadata=metadata,
                    distance=distance
                ))

            results.append(query_results)

        return results

    def phash_matches_any_registered(self, phash_value: str, hamming_thresh: int = 12) -> bool:
        """Check if phash matches any registered frame (demo version)"""
        try:
            candidate_hash = imagehash.hex_to_hash(phash_value)
        except ValueError:
            return False

        for stored_hash in self._phash_store:
            try:
                if candidate_hash - imagehash.hex_to_hash(stored_hash) <= hamming_thresh:
                    return True
            except ValueError:
                continue
        return False

    def save_to_disk(self) -> None:
        """Save index and metadata to disk"""
        index_file = self.index_path / "demo_index.faiss"
        metadata_file = self.index_path / "demo_metadata.json"

        with self._lock:
            # Save FAISS index
            if self._gpu_enabled:
                cpu_index = faiss.index_gpu_to_cpu(self._index)
                faiss.write_index(cpu_index, str(index_file))
            else:
                faiss.write_index(self._index, str(index_file))

            # Save metadata
            with open(metadata_file, 'w') as f:
                json.dump({
                    "metadata": self._metadata,
                    "phash_store": self._phash_store,
                    "dimension": self.dimension
                }, f, indent=2)

    def load_from_disk(self) -> bool:
        """Load index and metadata from disk"""
        index_file = self.index_path / "demo_index.faiss"
        metadata_file = self.index_path / "demo_metadata.json"

        if not index_file.exists() or not metadata_file.exists():
            return False

        try:
            # Load metadata first
            with open(metadata_file, 'r') as f:
                data = json.load(f)
                self._metadata = data.get("metadata", {})
                self._phash_store = data.get("phash_store", [])

            # Load FAISS index
            self._index = faiss.read_index(str(index_file))

            if self._gpu_enabled and self._gpu_resources:
                self._index = faiss.index_cpu_to_gpu(self._gpu_resources, 0, self._index)

            return True
        except Exception:
            return False

    def clear_index(self) -> None:
        """Clear the index (for testing)"""
        with self._lock:
            self._index.reset()
            self._metadata.clear()
            self._phash_store.clear()