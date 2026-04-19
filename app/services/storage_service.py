from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path

import cv2
from google.cloud import storage

from app.core.config import get_settings


@dataclass(slots=True)
class StoredObject:
    uri: str
    provider: str


class StorageService:
    def __init__(self) -> None:
        self.settings = get_settings()
        self.bucket_name = self.settings.gcs_bucket_name
        self._client = None
        if self.bucket_name:
            try:
                self._client = storage.Client()
            except Exception:
                self._client = None

    @property
    def gcs_enabled(self) -> bool:
        return bool(self.bucket_name and self._client)

    def store_frame(self, *, asset_id: int, timestamp_sec: float, frame_bgr) -> StoredObject:
        frame_name = f"{timestamp_sec:010.3f}".replace(".", "_") + ".jpg"
        local_dir = self.settings.frame_output_dir / f"asset_{asset_id}"
        local_dir.mkdir(parents=True, exist_ok=True)
        local_path = local_dir / frame_name
        cv2.imwrite(str(local_path), frame_bgr)

        if self.gcs_enabled:
            try:
                blob_path = f"{self.settings.gcs_prefix}/assets/{asset_id}/frames/{frame_name}"
                blob = self._client.bucket(self.bucket_name).blob(blob_path)
                blob.upload_from_filename(str(local_path), content_type="image/jpeg")
                return StoredObject(uri=f"gs://{self.bucket_name}/{blob_path}", provider="gcs")
            except Exception:
                pass

        return StoredObject(uri=str(local_path), provider="local")
