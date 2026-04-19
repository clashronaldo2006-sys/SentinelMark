"""Gemini-based visual verification layer (uses google-genai SDK).

Triggered ONLY after CLIP threshold is crossed. Returns a structured
verdict that the pipeline uses to suppress false positives.
"""
from __future__ import annotations

import json
import logging
from pathlib import Path
from typing import Any

import numpy as np

from app.core.config import get_settings
from app.services.storage.utils import resolve_to_local_path

logger = logging.getLogger(__name__)

# Lazy singleton client — created once, reused across calls.
_client = None


def _get_client():
    global _client
    if _client is not None:
        return _client
    try:
        from google import genai  # type: ignore
        settings = get_settings()
        if not settings.gemini_api_key:
            return None
        _client = genai.Client(api_key=settings.gemini_api_key)
        return _client
    except ImportError:
        logger.warning("google-genai not installed — Gemini verification skipped.")
        return None


_PROMPT = (
    "You are an expert copyright-infringement detector.\n"
    "You are given two video frames:\n"
    "  - Image 1: the ORIGINAL copyrighted frame (reference).\n"
    "  - Image 2: a SUSPECT frame from a potentially pirated video.\n\n"
    "Determine whether the suspect frame is a visual match for the original "
    "(direct copy, cropped, colour-graded, cam-recorded, mirrored, etc.).\n\n"
    "Respond with ONLY a JSON object — no markdown, no extra text:\n"
    '{"is_match": <true|false>, "confidence": <0.0–1.0>, '
    '"reasoning": "<one sentence>", "is_likely_deepfake": <true|false>}'
)


def verify_match(
    original_frame_uri: str,
    suspect_frame: np.ndarray,
) -> dict[str, Any]:
    """Compare an original registered frame against a suspect frame via Gemini.

    Always returns a dict — never raises.
    Keys: gemini_verdict, gemini_confidence, gemini_reasoning, is_likely_deepfake.
    """
    settings = get_settings()

    if not settings.enable_gemini_verification:
        return {"gemini_verdict": "skipped", "reason": "Feature disabled"}

    client = _get_client()
    if client is None:
        return {"gemini_verdict": "skipped", "reason": "No API key or library missing"}

    try:
        import cv2
        from PIL import Image  # type: ignore

        # Resolve original frame URI → local path
        if original_frame_uri.startswith("local://"):
            orig_path = resolve_to_local_path(original_frame_uri)
        else:
            orig_path = Path(original_frame_uri)

        if not orig_path.exists():
            return {"gemini_verdict": "skipped", "reason": f"Original frame not found: {orig_path}"}

        orig_img = Image.open(orig_path).convert("RGB")
        rgb = cv2.cvtColor(suspect_frame, cv2.COLOR_BGR2RGB)
        susp_img = Image.fromarray(rgb)

        response = client.models.generate_content(
            model=settings.gemini_model_name,
            contents=[_PROMPT, orig_img, susp_img],
        )

        raw = response.text.strip()

        # Strip markdown fences if present
        if raw.startswith("```"):
            parts = raw.split("```")
            raw = parts[1].lstrip("json").strip() if len(parts) > 1 else raw

        result = json.loads(raw)
        is_match: bool = bool(result.get("is_match", False))
        confidence: float = min(1.0, max(0.0, float(result.get("confidence", 0.0))))

        return {
            "gemini_verdict": "match" if is_match else "no_match",
            "gemini_confidence": round(confidence, 4),
            "gemini_reasoning": str(result.get("reasoning", "")),
            "is_likely_deepfake": bool(result.get("is_likely_deepfake", False)),
        }

    except json.JSONDecodeError as exc:
        logger.error("Gemini returned invalid JSON: %s", exc)
        return {"gemini_verdict": "error", "reason": f"Invalid JSON from Gemini: {exc}"}
    except Exception as exc:
        # Includes rate-limit (429), timeout, network errors — all non-fatal
        logger.warning("Gemini verification failed (non-fatal): %s", exc)
        return {"gemini_verdict": "error", "reason": str(exc)}
