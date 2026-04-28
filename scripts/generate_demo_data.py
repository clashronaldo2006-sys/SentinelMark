#!/usr/bin/env python
"""
SentinelMark Demo Data Generator
Creates sample videos and preloads FAISS index for piracy detection demo
"""

import os
import json
import numpy as np
import cv2
from pathlib import Path
from typing import List, Dict, Any

# Add project root to path
import sys
sys.path.insert(0, str(Path(__file__).parent.parent))

from app.services.fingerprint_engine import get_clip_embedding, get_phash, extract_frames

def create_sample_video(name: str, duration_sec: int = 5, width: int = 640, height: int = 480) -> str:
    """Create a sample video with distinctive visual patterns"""
    output_path = f"data/samples/{name}.mp4"
    os.makedirs("data/samples", exist_ok=True)

    fps = 30
    fourcc = cv2.VideoWriter_fourcc(*'mp4v')
    out = cv2.VideoWriter(output_path, fourcc, fps, (width, height))

    # Create frames with unique patterns for each video
    colors = [(255, 0, 0), (0, 255, 0), (0, 0, 255), (255, 255, 0), (255, 0, 255)]
    shapes = ["circle", "rectangle", "triangle", "star", "diamond"]

    for frame_idx in range(fps * duration_sec):
        frame = np.zeros((height, width, 3), dtype=np.uint8)

        # Background pattern
        for y in range(0, height, 50):
            for x in range(0, width, 50):
                cv2.rectangle(frame, (x, y), (x+25, y+25), (100, 100, 100), -1)

        # Unique content based on video name hash
        name_hash = hash(name) % len(colors)
        color = colors[name_hash]
        shape = shapes[name_hash]

        center_x = width // 2 + int(50 * np.sin(frame_idx / 10))
        center_y = height // 2 + int(30 * np.cos(frame_idx / 15))

        if shape == "circle":
            cv2.circle(frame, (center_x, center_y), 80, color, -1)
        elif shape == "rectangle":
            cv2.rectangle(frame, (center_x-60, center_y-40), (center_x+60, center_y+40), color, -1)
        elif shape == "triangle":
            pts = np.array([[center_x, center_y-60], [center_x-60, center_y+40], [center_x+60, center_y+40]], np.int32)
            cv2.fillPoly(frame, [pts], color)
        elif shape == "star":
            # Simple star shape
            cv2.circle(frame, (center_x, center_y), 70, color, -1)
            cv2.circle(frame, (center_x, center_y), 35, (255, 255, 255), -1)
        else:  # diamond
            pts = np.array([[center_x, center_y-50], [center_x+50, center_y], [center_x, center_y+50], [center_x-50, center_y]], np.int32)
            cv2.fillPoly(frame, [pts], color)

        # Add text overlay
        cv2.putText(frame, f"{name.upper()}", (50, 50), cv2.FONT_HERSHEY_SIMPLEX, 1, (255, 255, 255), 2)
        cv2.putText(frame, f"Frame {frame_idx}", (width-150, height-30), cv2.FONT_HERSHEY_SIMPLEX, 0.7, (255, 255, 255), 2)

        out.write(frame)

    out.release()
    print(f"Created sample video: {output_path}")
    return output_path

def generate_sample_dataset() -> Dict[str, Any]:
    """Generate sample videos and their metadata"""
    samples = [
        {"name": "movie_trailer_official", "type": "original", "title": "Action Movie Official Trailer"},
        {"name": "pirated_upload_1", "type": "piracy", "title": "Action Movie - Full Movie FREE"},
    ]

    dataset = {"samples": [], "embeddings": []}

    for sample in samples:
        # Create video (shorter for demo)
        video_path = create_sample_video(sample["name"], duration_sec=2)

        # Extract frames and compute fingerprints (every 0.5 seconds)
        frames = extract_frames(video_path, interval_sec=0.5)
        frame_data = []

        for frame in frames[:2]:  # Limit to 2 frames per video for demo
            phash = get_phash(frame.frame)
            embedding = get_clip_embedding(frame.frame)

            frame_data.append({
                "timestamp": frame.timestamp,
                "phash": phash,
                "embedding": embedding.tolist()
            })

        dataset["samples"].append({
            "name": sample["name"],
            "type": sample["type"],
            "title": sample["title"],
            "video_path": video_path,
            "frames": frame_data
        })

        print(f"Processed {sample['name']}: {len(frame_data)} frames")

    return dataset

def create_demo_metadata(dataset: Dict[str, Any]) -> Dict[str, Any]:
    """Create demo metadata for easy reference"""
    metadata = {
        "original_assets": [],
        "piracy_targets": [],
        "expected_matches": {}
    }

    for sample in dataset["samples"]:
        if sample["type"] == "original":
            metadata["original_assets"].append({
                "name": sample["name"],
                "title": sample["title"],
                "frame_count": len(sample["frames"])
            })
        else:
            metadata["piracy_targets"].append({
                "name": sample["name"],
                "title": sample["title"],
                "expected_match": "movie_trailer_official"  # All piracy samples should match the official trailer
            })
            metadata["expected_matches"][sample["name"]] = "movie_trailer_official"

    return metadata

def main():
    print("=== SentinelMark Demo Data Generator ===")

    # Generate sample dataset
    print("Generating sample videos and fingerprints...")
    dataset = generate_sample_dataset()

    # Save dataset metadata
    with open("data/samples/dataset.json", "w") as f:
        json.dump(dataset, f, indent=2)
    print("Saved dataset metadata to data/samples/dataset.json")

    # Create demo metadata
    metadata = create_demo_metadata(dataset)
    with open("data/samples/demo_metadata.json", "w") as f:
        json.dump(metadata, f, indent=2)
    print("Saved demo metadata to data/samples/demo_metadata.json")

    print("\n=== Demo Data Generation Complete ===")
    print(f"Created {len(dataset['samples'])} sample videos")
    print("\nReady to run: python scripts/demo_piracy_detection.py")

if __name__ == "__main__":
    main()