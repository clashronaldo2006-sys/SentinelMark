#!/usr/bin/env python
"""
Preload FAISS index with demo data for fast startup
"""

import sys
from pathlib import Path

# Add project root to path
sys.path.insert(0, str(Path(__file__).parent.parent))

from scripts.demo_faiss_manager import DemoFAISSManager
from app.services.fingerprint_engine import extract_frames, get_batch_embeddings, get_batch_phash_fingerprints
import logging

logging.basicConfig(level=logging.INFO)
logger = logging.getLogger(__name__)

def preload_demo_index():
    """Preload FAISS index with demo video data"""
    print("🎬 Preloading SentinelMark demo index...")

    # Initialize FAISS manager
    faiss_manager = DemoFAISSManager()

    # Check if already has data
    if not faiss_manager.is_empty:
        print(f"✅ Index already loaded with {faiss_manager.get_index_size()} vectors")
        return True

    # Demo video paths
    demo_videos = [
        ("data/samples/movie_trailer_official.mp4", "Official Movie Trailer"),
        ("data/samples/movie_clip_official.mp4", "Official Movie Clip"),
    ]

    total_frames = 0

    for video_path, asset_name in demo_videos:
        if not Path(video_path).exists():
            print(f"⚠️ Demo video not found: {video_path}")
            continue

        print(f"📥 Processing {asset_name}...")

        try:
            # Extract frames
            frames = extract_frames(video_path, interval_sec=2.0)  # Every 2 seconds for demo
            if not frames:
                print(f"❌ No frames extracted from {video_path}")
                continue

            print(f"   Extracted {len(frames)} frames")

            # Batch process fingerprints
            frame_arrays = [f.frame for f in frames]
            embeddings = get_batch_embeddings(frame_arrays)
            phashes = get_batch_phash_fingerprints(frame_arrays)

            # Index frames
            indexed = 0
            for frame_idx, (frame, embedding, phash) in enumerate(zip(frames, embeddings, phashes)):
                try:
                    faiss_manager.add_frame(
                        asset_id=asset_name.lower().replace(" ", "_"),
                        frame_id=frame_idx,
                        embedding=embedding,
                        phash=phash,
                        timestamp=frame.timestamp
                    )
                    indexed += 1
                except Exception as e:
                    logger.warning(f"Failed to index frame {frame_idx}: {e}")

            print(f"   ✅ Indexed {indexed} frames")
            total_frames += indexed

        except Exception as e:
            print(f"❌ Failed to process {video_path}: {e}")
            continue

    # Save the index
    faiss_manager.save_to_disk()

    print("\n✅ Demo index preloaded!")
    print(f"   Total frames indexed: {total_frames}")
    print(f"   Index saved to: data/faiss_index/")

    return total_frames > 0

if __name__ == "__main__":
    success = preload_demo_index()
    exit(0 if success else 1)