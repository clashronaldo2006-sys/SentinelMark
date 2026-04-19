"""Public audio detection API — wraps store.py functions."""
from __future__ import annotations

import logging
from typing import Any

from app.services.audio.store import compare_chromaprint, compare_mfcc, compare_transcript

logger = logging.getLogger(__name__)


def audio_score(candidate_media_path: str) -> dict[str, float]:
    """Return combined audio similarity signals.

    Each score is 0.0–1.0. Caller should weight these appropriately.
    All comparisons are non-blocking — failures return 0.0.
    """
    chromaprint = 0.0
    mfcc = 0.0
    transcript = 0.0

    try:
        chromaprint = compare_chromaprint(candidate_media_path)
    except Exception as exc:
        logger.warning("Chromaprint scoring failed: %s", exc)

    try:
        mfcc = compare_mfcc(candidate_media_path)
    except Exception as exc:
        logger.warning("MFCC scoring failed: %s", exc)

    try:
        transcript = compare_transcript(candidate_media_path)
    except Exception as exc:
        logger.warning("Transcript scoring failed: %s", exc)

    return {
        "chromaprint": float(chromaprint),
        "mfcc": float(mfcc),
        "transcript": float(transcript),
    }
