from pathlib import Path

from app.core.config import get_settings

def resolve_to_local_path(uri: str) -> Path:
    """Resolve a storage URI to a local file path for reading."""
    if not uri.startswith("local://"):
        raise ValueError(f"Unsupported URI scheme or not a local URI: {uri}")
    dest_path = uri.replace("local://", "", 1)
    return get_settings().frame_output_dir / dest_path
