from __future__ import annotations

from dataclasses import dataclass
from typing import Any

import cv2
import imagehash
import numpy as np
import torch
from PIL import Image
from transformers import CLIPModel, CLIPProcessor

from app.core.config import get_settings


@dataclass(slots=True)
class ExtractedFrame:
    timestamp: float
    frame: np.ndarray


_settings = get_settings()
_device: torch.device | None = None
_processor: CLIPProcessor | None = None
_model: CLIPModel | None = None


def _resolve_device() -> torch.device:
    if torch.cuda.is_available():
        try:
            probe = torch.zeros(1, device="cuda")
            _ = probe + 1
            return torch.device("cuda")
        except Exception:
            pass

    return torch.device("cpu")


def _get_model_bundle() -> tuple[torch.device, CLIPProcessor, CLIPModel]:
    global _device, _processor, _model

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

    capture = cv2.VideoCapture(video_path)
    if not capture.isOpened():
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

    if return_timestamps:
        return [item.frame for item in frames], [item.timestamp for item in frames]

    return frames


def get_clip_embedding(frame: np.ndarray) -> np.ndarray:
    device, processor, model = _get_model_bundle()
    rgb_frame = cv2.cvtColor(frame, cv2.COLOR_BGR2RGB)
    pil_image = Image.fromarray(rgb_frame)
    inputs = processor(images=pil_image, return_tensors="pt")
    inputs = {key: value.to(device) for key, value in inputs.items()}

    with torch.inference_mode():
        embedding_output = model.get_image_features(**inputs)
        if isinstance(embedding_output, torch.Tensor):
            embedding = embedding_output
        elif hasattr(embedding_output, "image_embeds"):
            embedding = embedding_output.image_embeds
        elif hasattr(embedding_output, "pooler_output"):
            embedding = embedding_output.pooler_output
        else:
            raise TypeError(f"Unsupported CLIP embedding output type: {type(embedding_output)!r}")
        embedding = torch.nn.functional.normalize(embedding, p=2, dim=-1)

    return embedding[0].detach().cpu().numpy().astype("float32")


def get_phash(frame: np.ndarray) -> str:
    rgb_frame = cv2.cvtColor(frame, cv2.COLOR_BGR2RGB)
    pil_image = Image.fromarray(rgb_frame)
    return str(imagehash.phash(pil_image))


def get_runtime_device() -> str:
    device, _, _ = _get_model_bundle()
    return str(device)


def get_embedding_dimension() -> int:
    _, _, model = _get_model_bundle()
    return int(getattr(model.config, "projection_dim", 768))


def frame_to_dict(extracted_frame: ExtractedFrame) -> dict[str, Any]:
    return {"timestamp": extracted_frame.timestamp, "frame": extracted_frame.frame}
