"""Detection pipeline orchestrator.

Flow (exact):
  Download → Frames → pHash gate → CLIP → Gemini verify → Suppression → Verdict

Cleanup of temp files is guaranteed via try/finally.
"""
from __future__ import annotations

import logging
import os
from pathlib import Path
from urllib.parse import urlparse

from app.services.detector.matcher import match_video
from app.services.detector.scorer import score
from app.services.fingerprint_engine import extract_frames

logger = logging.getLogger(__name__)

TMP_DIR = Path("data/tmp")


def _download(url: str) -> str:
    try:
        import yt_dlp  # type: ignore
    except ImportError as exc:
        raise RuntimeError("yt-dlp is required to detect remote URLs") from exc

    TMP_DIR.mkdir(parents=True, exist_ok=True)
    outtmpl = str(TMP_DIR / "%(id)s.%(ext)s")
    options = {
        "format": "best[ext=mp4]/best",
        "outtmpl": outtmpl,
        "quiet": True,
        "no_warnings": True,
        "noplaylist": True,
    }
    with yt_dlp.YoutubeDL(options) as dl:
        info = dl.extract_info(url, download=True)
        return dl.prepare_filename(info)


def _resolve_media_path(payload: str) -> tuple[str, bool]:
    candidate = Path(payload)
    if candidate.exists():
        return str(candidate), False
    parsed = urlparse(payload)
    if parsed.scheme in {"http", "https"}:
        return _download(payload), True
    raise ValueError(f"Unsupported candidate payload: {payload!r}")


def detect_url(url: str) -> dict[str, object]:
    """Run the full detection pipeline for a URL.

    Always returns a dict — never raises externally.
    """
    from app.core.config import get_settings
    settings = get_settings()

    media_path, cleanup = _resolve_media_path(url)

    try:
        # --- Frame extraction ---
        try:
            frames, timestamps = extract_frames(media_path, interval_sec=8, return_timestamps=True)
        except Exception as exc:
            logger.error("Frame extraction failed for %s: %s", url, exc)
            frames, timestamps = [], []

        if not frames:
            return _empty_result(url, "No frames extracted")

        # --- Visual matching (pHash → CLIP → FAISS) ---
        visual_matches = match_video(frames, timestamps)

        # --- Audio (optional, non-blocking) ---
        audio: dict | None = None
        if settings.enable_audio:
            try:
                from app.services.audio.audio_detector import audio_score
                audio = audio_score(media_path)
            except Exception as exc:
                logger.warning("Audio scoring skipped: %s", exc)

        # --- Scoring ---
        verdict: dict = score(visual_matches, audio)

        # --- Gemini Verification (only when CLIP says match) ---
        if (
            settings.enable_gemini_verification
            and visual_matches
            and verdict.get("verdict") in {"partial_match", "strong_match"}
        ):
            _run_gemini_verification(visual_matches, verdict)

        # Strip raw numpy frames before returning (not serialisable)
        for m in visual_matches:
            m.pop("suspect_frame", None)

        top_asset_id = next(
            (m["asset_id"] for m in visual_matches if m.get("asset_id") is not None),
            None,
        )

        return {
            "url": url,
            "media_path": media_path,
            "asset_id": top_asset_id,
            "visual_matches": visual_matches[:10],
            "audio": audio,
            "verdict": verdict,
        }

    finally:
        if cleanup:
            try:
                os.remove(media_path)
            except OSError:
                pass


def _run_gemini_verification(visual_matches: list[dict], verdict: dict) -> None:
    """Mutates *verdict* in place with Gemini result."""
    try:
        from app.core.database import get_session
        from app.models.models import AssetFrame
        from app.services.detector.gemini_verifier import verify_match

        best = max(visual_matches, key=lambda x: x["similarity"])
        suspect_frame = best.get("suspect_frame")
        if suspect_frame is None:
            return

        db = get_session()
        try:
            original_frame = (
                db.query(AssetFrame)
                .filter(AssetFrame.faiss_id == best["faiss_id"])
                .first()
            )
        finally:
            db.close()

        if not original_frame or not original_frame.frame_path:
            return

        gemini_result = verify_match(original_frame.frame_path, suspect_frame)
        verdict["gemini"] = gemini_result

        # Hard override: Gemini says it's NOT a match with high confidence
        if (
            gemini_result.get("gemini_verdict") == "no_match"
            and float(gemini_result.get("gemini_confidence", 0.0)) > 0.8
        ):
            verdict["verdict"] = "no_match"
            verdict["reason"] = "Gemini override: false positive"

    except Exception as exc:
        logger.warning("Gemini verification step failed (non-fatal): %s", exc)


def _empty_result(url: str, reason: str) -> dict[str, object]:
    return {
        "url": url,
        "media_path": None,
        "asset_id": None,
        "visual_matches": [],
        "audio": None,
        "verdict": {"confidence": 0.0, "verdict": "no_match", "reason": reason},
    }
