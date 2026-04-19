from __future__ import annotations

import argparse
import sys
from pathlib import Path

ROOT_DIR = Path(__file__).resolve().parents[1]
if str(ROOT_DIR) not in sys.path:
    sys.path.insert(0, str(ROOT_DIR))

from app.services.faiss_manager import FAISSManager
from app.services.fingerprint_engine import extract_frames, get_clip_embedding, get_embedding_dimension, get_phash


def run_pipeline(video_path: str, interval_sec: float = 2.0, threshold: float = 0.8) -> None:
    path = Path(video_path)
    if not path.exists():
        raise FileNotFoundError(f"Video not found: {video_path}")

    frames = extract_frames(str(path), interval_sec=interval_sec)
    print(f"Frames extracted: {len(frames)}")
    if not frames:
        return

    faiss_manager = FAISSManager(dimension=get_embedding_dimension())

    for idx, extracted in enumerate(frames, start=1):
        embedding = get_clip_embedding(extracted.frame)
        phash = get_phash(extracted.frame)
        faiss_id = faiss_manager.add(embedding, metadata_id=idx)
        matches = faiss_manager.search(embedding, k=5, threshold=threshold)

        print(
            f"Frame {idx}: timestamp={extracted.timestamp:.2f}s dim={embedding.shape[0]} "
            f"phash={phash} faiss_id={faiss_id} matches={[(m.metadata_id, round(m.score, 4)) for m in matches]}"
        )

    print("Embeddings generated (768-dim target) and FAISS search working.")


def main() -> None:
    parser = argparse.ArgumentParser(description="Run the SentinelMark Phase 1 pipeline.")
    parser.add_argument("video_path", help="Path to the input video file.")
    parser.add_argument("--interval", type=float, default=2.0, help="Frame extraction interval in seconds.")
    parser.add_argument("--threshold", type=float, default=0.8, help="Similarity threshold.")
    args = parser.parse_args()

    run_pipeline(args.video_path, interval_sec=args.interval, threshold=args.threshold)


if __name__ == "__main__":
    main()
