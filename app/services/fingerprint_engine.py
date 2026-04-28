from __future__ import annotations

from dataclasses import dataclass
from typing import Any
import logging

import cv2
import imagehash
import numpy as np
from PIL import Image

from app.core.config import get_settings

logger = logging.getLogger(__name__)

# Lazy imports for ML dependencies
_torch_available = False
_transformers_available = False

try:
    import torch
    from transformers import CLIPModel, CLIPProcessor
    _torch_available = True
    _transformers_available = True
except (ImportError, OSError):
    torch = None
    CLIPModel = None
    CLIPProcessor = None


@dataclass(slots=True)
class ExtractedFrame:
    timestamp: float
    frame: np.ndarray


_settings = get_settings()
_device: Any = None
_processor: Any = None
_model: Any = None


def _resolve_device() -> Any:
    if not _torch_available or torch is None:
        return None

    if torch.cuda.is_available():
        try:
            probe = torch.zeros(1, device="cuda")
            _ = probe + 1
            return torch.device("cuda")
        except Exception:
            pass

    return torch.device("cpu")


def _get_model_bundle() -> tuple[Any, Any, Any]:
    global _device, _processor, _model

    if not _torch_available or not _transformers_available:
        raise RuntimeError("PyTorch and transformers not available. ML features disabled.")

    if _device is None:
        _device = _resolve_device()

    if _processor is None:
        _processor = CLIPProcessor.from_pretrained(_settings.clip_model_name)

    if _model is None:
        _model = CLIPModel.from_pretrained(_settings.clip_model_name)
        _model.to(_device)
        _model.eval()

    return _device, _processor, _model


def extract_frames(
    video_path: str,
    interval_sec: float | None = None,
    return_timestamps: bool = False,
) -> list[ExtractedFrame] | tuple[list[np.ndarray], list[float]]:
    interval = interval_sec if interval_sec is not None else _settings.frame_interval_sec
    if interval <= 0:
        raise ValueError("interval_sec must be > 0")

    logger.info(f"Extracting frames from {video_path} at {interval}s intervals")
    capture = cv2.VideoCapture(video_path)
    if not capture.isOpened():
        logger.error(f"Unable to open video: {video_path}")
        raise FileNotFoundError(f"Unable to open video: {video_path}")

    fps = capture.get(cv2.CAP_PROP_FPS) or 0
    if fps <= 0:
        fps = 1.0

    step = max(int(round(fps * interval)), 1)
    frames: list[ExtractedFrame] = []
    frame_idx = 0

    try:
        while True:
            success, frame = capture.read()
            if not success:
                break

            if frame_idx % step == 0:
                timestamp = frame_idx / fps
                frames.append(ExtractedFrame(timestamp=timestamp, frame=frame))

            frame_idx += 1
    finally:
        capture.release()

    logger.info(f"Extracted {len(frames)} frames from {video_path}")
    if return_timestamps:
        return [item.frame for item in frames], [item.timestamp for item in frames]

    return frames


def get_clip_embedding(frame: np.ndarray) -> np.ndarray:
    """
    Generate CLIP embedding for a video frame.

    Falls back to deterministic demo embeddings if ML libraries unavailable.
    """
    if not _torch_available or not _transformers_available:
        logger.warning("PyTorch/transformers not available, using demo embeddings")
        return _get_demo_embedding(frame)

    try:
        device, processor, model = _get_model_bundle()

        # Convert BGR to RGB and to PIL
        rgb_frame = cv2.cvtColor(frame, cv2.COLOR_BGR2RGB)
        pil_image = Image.fromarray(rgb_frame)

        # Process with CLIP
        inputs = processor(images=pil_image, return_tensors="pt")
        inputs = {k: v.to(device) for k, v in inputs.items()}

        with torch.no_grad():
            outputs = model.get_image_features(**inputs)

        # Convert to numpy and normalize
        embedding = outputs.cpu().numpy().astype(np.float32).flatten()
        embedding = embedding / np.linalg.norm(embedding)

        return embedding

    except Exception as e:
        logger.warning(f"CLIP embedding failed: {e}, falling back to demo")
        return _get_demo_embedding(frame)


def _get_demo_embedding(frame: np.ndarray) -> np.ndarray:
    """Generate deterministic demo embedding for testing."""
    rgb_frame = cv2.cvtColor(frame, cv2.COLOR_BGR2RGB)

    # Create deterministic seed from frame content
    pixel_sum = np.sum(rgb_frame.astype(np.uint32))
    np.random.seed(pixel_sum % 2**32)

    # Generate CLIP-dimension embedding
    embedding = np.random.randn(768).astype(np.float32)
    embedding = embedding / np.linalg.norm(embedding)

    return embedding


def get_phash_fingerprint(frame: np.ndarray) -> str:
    """
    Generate perceptual hash fingerprint for a video frame.
    """
    rgb_frame = cv2.cvtColor(frame, cv2.COLOR_BGR2RGB)
    pil_image = Image.fromarray(rgb_frame)
    return str(imagehash.phash(pil_image))


def get_batch_embeddings(frames: list[np.ndarray]) -> np.ndarray:
    """
    Generate CLIP embeddings for multiple frames in batch.

    Falls back to individual processing if batch fails.
    """
    if not frames:
        return np.array([])

    if not _torch_available or not _transformers_available:
        logger.warning("PyTorch/transformers not available, using individual demo embeddings")
        return np.array([_get_demo_embedding(frame) for frame in frames])

    try:
        device, processor, model = _get_model_bundle()

        # Convert frames to PIL images
        pil_images = []
        for frame in frames:
            rgb_frame = cv2.cvtColor(frame, cv2.COLOR_BGR2RGB)
            pil_images.append(Image.fromarray(rgb_frame))

        # Batch process with CLIP
        inputs = processor(images=pil_images, return_tensors="pt")
        inputs = {k: v.to(device) for k, v in inputs.items()}

        with torch.no_grad():
            outputs = model.get_image_features(**inputs)

        # Convert to numpy and normalize
        embeddings = outputs.cpu().numpy().astype(np.float32)
        # Normalize each embedding
        norms = np.linalg.norm(embeddings, axis=1, keepdims=True)
        embeddings = embeddings / norms

        return embeddings

    except Exception as e:
        logger.warning(f"Batch CLIP embedding failed: {e}, falling back to individual processing")
        return np.array([get_clip_embedding(frame) for frame in frames])


def get_batch_phash_fingerprints(frames: list[np.ndarray]) -> list[str]:
    """
    Generate perceptual hash fingerprints for multiple frames.
    """
    return [get_phash_fingerprint(frame) for frame in frames]


def get_runtime_device() -> str:
    return "cpu (simulated)"


def get_embedding_dimension() -> int:
    return 768  # CLIP dimension


def frame_to_dict(extracted_frame: ExtractedFrame) -> dict[str, Any]:
    return {"timestamp": extracted_frame.timestamp, "frame": extracted_frame.frame}
