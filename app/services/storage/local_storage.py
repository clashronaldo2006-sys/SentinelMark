import shutil
from pathlib import Path

from app.core.config import get_settings
from .base import BaseStorage

class LocalStorage(BaseStorage):
    def __init__(self):
        self.base_dir = get_settings().frame_output_dir
        self.base_dir.mkdir(parents=True, exist_ok=True)

    def upload(self, local_path: str | Path, dest_path: str) -> str:
        """Upload a local file to the local storage provider and return its URI."""
        dest = self.base_dir / dest_path
        dest.parent.mkdir(parents=True, exist_ok=True)
        shutil.copy2(local_path, dest)
        # Normalize to forward slashes for URI consistency
        normalized_dest = str(Path(dest_path).as_posix())
        return f"local://{normalized_dest}"
