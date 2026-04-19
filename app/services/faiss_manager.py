from __future__ import annotations

import json
import threading
from dataclasses import dataclass
from pathlib import Path

import imagehash
import numpy as np

from app.core.config import get_settings
from app.core.database import get_session
from app.models.models import AssetFrame

try:
    import faiss
except ImportError as exc:  # pragma: no cover - surfaced at runtime
    raise RuntimeError("faiss is required for FAISSManager") from exc


@dataclass(slots=True)
class SearchResult:
    faiss_id: int
    metadata_id: int
    score: float


class FAISSManager:
    def __init__(self, dimension: int = 768, use_gpu: bool = True) -> None:
        self.dimension = dimension
        self._index = faiss.IndexFlatIP(dimension)
        self._gpu_enabled = False
        self._gpu_resources = None
        self._index_to_metadata: dict[int, int] = {}
        self._lock = threading.Lock()
        
        self.settings = get_settings()
        self.index_path = self.settings.faiss_index_path
        self.index_path.mkdir(parents=True, exist_ok=True)
        
        self.save_interval = 50
        self._adds_since_save = 0

        if use_gpu and hasattr(faiss, "StandardGpuResources"):
            try:
                self._gpu_resources = faiss.StandardGpuResources()
                self._index = faiss.index_cpu_to_gpu(self._gpu_resources, 0, self._index)
                self._gpu_enabled = True
            except Exception:
                self._gpu_enabled = False
                
        self.load_index(self.index_path)

    @property
    def gpu_enabled(self) -> bool:
        return self._gpu_enabled

    @property
    def size(self) -> int:
        with self._lock:
            return len(self._index_to_metadata)

    def add(self, embedding: np.ndarray, metadata_id: int) -> int:
        vector = self._prepare_vector(embedding)
        with self._lock:
            faiss_id = len(self._index_to_metadata)
            self._index.add(vector)
            self._index_to_metadata[faiss_id] = metadata_id
            self._adds_since_save += 1
            
            should_save = self._adds_since_save >= self.save_interval
            
        if should_save:
            self.save_index(self.index_path)
            
        return faiss_id

    def search(self, query: np.ndarray, k: int = 5, threshold: float = 0.8) -> list[SearchResult]:
        if self.size == 0:
            return []

        vector = self._prepare_vector(query)
        with self._lock:
            scores, indices = self._index.search(vector, k)

        matches: list[SearchResult] = []

        for score, faiss_idx in zip(scores[0], indices[0], strict=False):
            if faiss_idx < 0 or float(score) < threshold:
                continue

            with self._lock:
                metadata_id = self._index_to_metadata.get(int(faiss_idx))
            if metadata_id is None:
                continue

            matches.append(SearchResult(faiss_id=int(faiss_idx), metadata_id=metadata_id, score=float(score)))

        return matches

    def search_batch(self, queries: list[np.ndarray], k: int = 5, threshold: float = 0.8) -> list[list[dict[str, float | int]]]:
        if not queries or self.size == 0:
            return [[] for _ in queries]

        vectors = np.vstack([self._prepare_vector(query) for query in queries])
        with self._lock:
            scores, indices = self._index.search(vectors, k)
            metadata_map = dict(self._index_to_metadata)

        batch_results: list[list[dict[str, float | int]]] = []
        for row_scores, row_indices in zip(scores, indices, strict=False):
            matches: list[dict[str, float | int]] = []
            for score, faiss_idx in zip(row_scores, row_indices, strict=False):
                if faiss_idx < 0 or float(score) < threshold:
                    continue
                metadata_id = metadata_map.get(int(faiss_idx))
                if metadata_id is None:
                    continue
                matches.append(
                    {
                        "asset_id": int(metadata_id),
                        "faiss_id": int(faiss_idx),
                        "similarity": float(score),
                    }
                )
            batch_results.append(matches)

        return batch_results

    def phash_matches_any_registered(self, phash_value: str, hamming_thresh: int = 12) -> bool:
        candidate_hash = imagehash.hex_to_hash(phash_value)
        db = get_session()
        try:
            registered_hashes = db.query(AssetFrame.phash).all()
        finally:
            db.close()

        for (stored_hash,) in registered_hashes:
            if not stored_hash:
                continue
            if candidate_hash - imagehash.hex_to_hash(stored_hash) <= hamming_thresh:
                return True
        return False

    def _prepare_vector(self, vector: np.ndarray) -> np.ndarray:
        array = np.asarray(vector, dtype="float32")
        if array.ndim == 1:
            array = array.reshape(1, -1)

        if array.shape[1] != self.dimension:
            raise ValueError(f"Expected embedding dimension {self.dimension}, got {array.shape[1]}")

        faiss.normalize_L2(array)
        return array

    def save_index(self, path: Path) -> None:
        with self._lock:
            self._adds_since_save = 0
            
            index_file = path / "faiss.index"
            meta_file = path / "metadata.json"
            
            # Move index to CPU if needed to save
            if self._gpu_enabled:
                cpu_index = faiss.index_gpu_to_cpu(self._index)
                faiss.write_index(cpu_index, str(index_file))
            else:
                faiss.write_index(self._index, str(index_file))
                
            with open(meta_file, "w") as f:
                json.dump(self._index_to_metadata, f)

    def load_index(self, path: Path) -> None:
        index_file = path / "faiss.index"
        meta_file = path / "metadata.json"
        
        if not index_file.exists() or not meta_file.exists():
            return
            
        with self._lock:
            try:
                cpu_index = faiss.read_index(str(index_file))
                if self._gpu_enabled:
                    self._index = faiss.index_cpu_to_gpu(self._gpu_resources, 0, cpu_index)
                else:
                    self._index = cpu_index
                    
                with open(meta_file, "r") as f:
                    meta_dict = json.load(f)
                    self._index_to_metadata = {int(k): v for k, v in meta_dict.items()}
            except Exception:
                # Fallback to empty if load fails
                self._index = faiss.IndexFlatIP(self.dimension)
                if self._gpu_enabled:
                    self._index = faiss.index_cpu_to_gpu(self._gpu_resources, 0, self._index)
                self._index_to_metadata = {}


faiss_manager = FAISSManager()
