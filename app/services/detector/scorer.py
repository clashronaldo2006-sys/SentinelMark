"""Scoring engine — combines visual, audio, and streak signals into a verdict."""
from __future__ import annotations


# Scoring weights (must sum to 1.0 when all signals are present)
_W_VISUAL = 0.55      # CLIP cosine similarity
_W_STREAK = 0.20      # Temporal consistency of matches
_W_AUDIO_MFCC = 0.10  # MFCC spectral similarity
_W_AUDIO_TRANSCRIPT = 0.10  # Whisper transcript overlap
_W_AUDIO_CHROMA = 0.05      # Chromaprint acoustic hash


def score(matches: list[dict], audio: dict | None = None) -> dict[str, float | int | str]:
    """Compute a final confidence score and verdict label.

    Args:
        matches: list of CLIP match dicts (must have 'similarity' and 'timestamp').
        audio:   dict from audio_score() with keys chromaprint, mfcc, transcript.

    Returns:
        dict with confidence, verdict, component scores, and match stats.
    """
    if not matches:
        return {
            "confidence": 0.0,
            "verdict": "no_match",
            "avg_similarity": 0.0,
            "matches": 0,
            "streak": 0,
            "audio_score": 0.0,
        }

    # --- Visual: average CLIP cosine similarity ---
    similarities = [float(m["similarity"]) for m in matches]
    avg_sim = sum(similarities) / len(similarities)

    # --- Streak: consecutive temporal matches (window ≤ 10 s) ---
    timestamps = sorted(float(m["timestamp"]) for m in matches)
    streak = best_streak = 1
    for i in range(1, len(timestamps)):
        if timestamps[i] - timestamps[i - 1] <= 10:
            streak += 1
            best_streak = max(best_streak, streak)
        else:
            streak = 1

    streak_score = min(1.0, best_streak / 5)  # saturates at 5 consecutive frames

    # --- Audio: weighted blend of all three signals ---
    audio_score = 0.0
    chroma = mfcc = transcript = 0.0
    if audio:
        chroma = float(audio.get("chromaprint", 0.0))
        mfcc = float(audio.get("mfcc", 0.0))
        transcript = float(audio.get("transcript", 0.0))
        total_audio_weight = _W_AUDIO_CHROMA + _W_AUDIO_MFCC + _W_AUDIO_TRANSCRIPT
        audio_score = (
            chroma * _W_AUDIO_CHROMA
            + mfcc * _W_AUDIO_MFCC
            + transcript * _W_AUDIO_TRANSCRIPT
        ) / total_audio_weight

    # --- Final confidence (weighted blend) ---
    visual_contrib = avg_sim * _W_VISUAL
    streak_contrib = streak_score * _W_STREAK
    audio_weight_total = _W_AUDIO_MFCC + _W_AUDIO_TRANSCRIPT + _W_AUDIO_CHROMA
    audio_contrib = audio_score * audio_weight_total if audio else 0.0

    # Normalise so visual+streak always sum to a comparable scale
    base_weight = _W_VISUAL + _W_STREAK
    if audio:
        confidence = min(1.0, visual_contrib + streak_contrib + audio_contrib)
    else:
        # Re-normalise to 1.0 when no audio
        confidence = min(1.0, (visual_contrib + streak_contrib) / base_weight)

    # --- Verdict ---
    if confidence > 0.80:
        verdict = "strong_match"
    elif confidence > 0.50:
        verdict = "partial_match"
    else:
        verdict = "no_match"

    return {
        "confidence": round(confidence, 4),
        "verdict": verdict,
        "avg_similarity": round(avg_sim, 4),
        "matches": len(matches),
        "streak": best_streak,
        "audio_score": round(audio_score, 4),
        "audio_detail": {
            "chromaprint": round(chroma, 4),
            "mfcc": round(mfcc, 4),
            "transcript": round(transcript, 4),
        },
    }
