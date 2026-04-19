"""Audio fingerprint store — per-asset audio signatures."""
from __future__ import annotations

import hashlib
import logging
import os
import subprocess
import tempfile
from pathlib import Path
from threading import Lock
from typing import Any

import numpy as np

logger = logging.getLogger(__name__)

# ---------------------------------------------------------------------------
# In-memory audio fingerprint registry (extend to DB in production)
# In-memory store is keyed by asset_id → {chromaprint, mfcc_mean, transcript}
# ---------------------------------------------------------------------------
_registry: dict[int, dict[str, Any]] = {}
_registry_lock = Lock()


# ---------------------------------------------------------------------------
# Shared Whisper model (lazy-loaded once)
# ---------------------------------------------------------------------------
_whisper_model = None
_whisper_lock = Lock()


def _get_whisper():
    global _whisper_model
    with _whisper_lock:
        if _whisper_model is None:
            try:
                import whisper  # type: ignore
                _whisper_model = whisper.load_model("base")
                logger.info("Whisper model loaded (base).")
            except ImportError:
                logger.warning("openai-whisper not installed — transcription disabled.")
    return _whisper_model


# ---------------------------------------------------------------------------
# Audio extraction helper
# ---------------------------------------------------------------------------

def _extract_wav(media_path: str) -> tuple[str, bool]:
    """Extract audio track to a temp WAV. Returns (wav_path, is_temp)."""
    if media_path.lower().endswith((".wav",)):
        return media_path, False

    tmp = tempfile.mktemp(suffix=".wav")
    try:
        subprocess.run(
            [
                "ffmpeg", "-y", "-i", media_path,
                "-vn", "-acodec", "pcm_s16le",
                "-ar", "16000", "-ac", "1", tmp,
            ],
            check=True,
            stdout=subprocess.DEVNULL,
            stderr=subprocess.DEVNULL,
        )
        return tmp, True
    except Exception as exc:
        logger.warning("ffmpeg audio extraction failed: %s", exc)
        return media_path, False


def _cleanup(path: str, is_temp: bool) -> None:
    if is_temp and os.path.exists(path):
        try:
            os.remove(path)
        except OSError:
            pass


# ---------------------------------------------------------------------------
# Registration — called when an asset is processed (Phase 1 pipeline)
# ---------------------------------------------------------------------------

def register_asset_audio(asset_id: int, media_path: str) -> dict[str, Any]:
    """Extract and store audio fingerprints for a registered asset."""
    signature: dict[str, Any] = {}

    wav_path, is_temp = _extract_wav(media_path)
    try:
        # MFCC fingerprint
        mfcc_sig = _compute_mfcc(wav_path)
        if mfcc_sig is not None:
            signature["mfcc"] = mfcc_sig

        # Whisper transcript hash
        transcript = _transcribe(wav_path)
        if transcript:
            signature["transcript"] = transcript
            signature["transcript_hash"] = hashlib.md5(transcript.lower().strip().encode()).hexdigest()

    finally:
        _cleanup(wav_path, is_temp)

    with _registry_lock:
        _registry[asset_id] = signature

    logger.info("Audio fingerprint registered for asset %d.", asset_id)
    return signature


# ---------------------------------------------------------------------------
# Comparison — called from detect pipeline
# ---------------------------------------------------------------------------

def compare_chromaprint(candidate_audio_path: str) -> float:
    """
    Acoustic fingerprint similarity using Chromaprint / acoustid.
    Returns 0.0–1.0.  Gracefully returns 0.0 if library unavailable.
    """
    try:
        import acoustid  # type: ignore

        wav, is_temp = _extract_wav(candidate_audio_path)
        try:
            duration, fp = acoustid.fingerprint_file(wav)
            # Compare against registered assets
            best = 0.0
            with _registry_lock:
                registered = dict(_registry)
            for asset_id, sig in registered.items():
                stored_fp = sig.get("chromaprint_fp")
                if stored_fp and fp:
                    # Simple hamming-like similarity via XOR count
                    similarity = _chromaprint_similarity(fp, stored_fp)
                    best = max(best, similarity)
            return best
        finally:
            _cleanup(wav, is_temp)

    except ImportError:
        logger.debug("acoustid not installed — skipping Chromaprint.")
        return 0.0
    except Exception as exc:
        logger.warning("Chromaprint comparison failed: %s", exc)
        return 0.0


def compare_mfcc(candidate_audio_path: str) -> float:
    """
    MFCC feature comparison using librosa + cosine similarity.
    Returns 0.0–1.0.
    """
    try:
        candidate_mfcc = _compute_mfcc(candidate_audio_path)
        if candidate_mfcc is None:
            return 0.0

        best = 0.0
        with _registry_lock:
            registered = dict(_registry)

        for asset_id, sig in registered.items():
            stored = sig.get("mfcc")
            if stored is None:
                continue
            sim = _cosine_similarity(candidate_mfcc, stored)
            best = max(best, sim)

        return float(best)

    except Exception as exc:
        logger.warning("MFCC comparison failed: %s", exc)
        return 0.0


def compare_transcript(candidate_audio_path: str) -> float:
    """
    Whisper transcript similarity using token overlap (Jaccard).
    Returns 0.0–1.0.
    """
    try:
        candidate_text = _transcribe(candidate_audio_path)
        if not candidate_text:
            return 0.0

        best = 0.0
        with _registry_lock:
            registered = dict(_registry)

        for asset_id, sig in registered.items():
            stored_text = sig.get("transcript", "")
            if stored_text:
                sim = _jaccard_similarity(candidate_text, stored_text)
                best = max(best, sim)

        return float(best)

    except Exception as exc:
        logger.warning("Transcript comparison failed: %s", exc)
        return 0.0


# ---------------------------------------------------------------------------
# Internals
# ---------------------------------------------------------------------------

def _compute_mfcc(audio_path: str) -> np.ndarray | None:
    """Compute mean MFCC feature vector (13-dim)."""
    try:
        import librosa  # type: ignore

        wav, is_temp = _extract_wav(audio_path)
        try:
            y, sr = librosa.load(wav, sr=16000, mono=True, duration=60)
            mfcc = librosa.feature.mfcc(y=y, sr=sr, n_mfcc=13)
            return mfcc.mean(axis=1)  # shape (13,)
        finally:
            _cleanup(wav, is_temp)

    except ImportError:
        logger.debug("librosa not installed — skipping MFCC.")
        return None
    except Exception as exc:
        logger.warning("MFCC computation failed: %s", exc)
        return None


def _transcribe(audio_path: str) -> str:
    """Run Whisper transcription and return lowercase text."""
    model = _get_whisper()
    if model is None:
        return ""
    try:
        wav, is_temp = _extract_wav(audio_path)
        try:
            result = model.transcribe(wav, fp16=False, language=None, verbose=False)
            return str(result.get("text", "")).strip().lower()
        finally:
            _cleanup(wav, is_temp)
    except Exception as exc:
        logger.warning("Whisper transcription failed: %s", exc)
        return ""


def _cosine_similarity(a: np.ndarray, b: np.ndarray) -> float:
    a, b = np.asarray(a, dtype=float), np.asarray(b, dtype=float)
    denom = np.linalg.norm(a) * np.linalg.norm(b)
    if denom == 0:
        return 0.0
    return float(np.dot(a, b) / denom)


def _jaccard_similarity(text_a: str, text_b: str) -> float:
    tokens_a = set(text_a.lower().split())
    tokens_b = set(text_b.lower().split())
    if not tokens_a or not tokens_b:
        return 0.0
    return len(tokens_a & tokens_b) / len(tokens_a | tokens_b)


def _chromaprint_similarity(fp_a: bytes, fp_b: bytes) -> float:
    """Very rough similarity — byte overlap ratio."""
    try:
        len_min = min(len(fp_a), len(fp_b))
        if len_min == 0:
            return 0.0
        matches = sum(a == b for a, b in zip(fp_a[:len_min], fp_b[:len_min]))
        return matches / len_min
    except Exception:
        return 0.0
