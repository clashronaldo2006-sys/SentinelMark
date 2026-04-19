import time
import requests
import sys
from pathlib import Path
import cv2
import numpy as np

API_URL = "http://localhost:8000"

def create_dummy_video(path: str):
    print("Creating a sample video...")
    fps = 30
    duration_sec = 2
    width, height = 640, 480
    
    fourcc = cv2.VideoWriter_fourcc(*'mp4v')
    out = cv2.VideoWriter(path, fourcc, fps, (width, height))
    
    for i in range(fps * duration_sec):
        frame = np.zeros((height, width, 3), dtype=np.uint8)
        color = (i * 2 % 255, 100, 200 - (i % 100))
        cv2.rectangle(frame, (100, 100), (500, 300), color, -1)
        cv2.putText(frame, f"Frame {i}", (200, 240), cv2.FONT_HERSHEY_SIMPLEX, 2, (255, 255, 255), 3)
        out.write(frame)
        
    out.release()
    print(f"Sample video created at {path}")

def run_demo():
    print("=== SentinelMark Phase 1 Demo ===")
    
    dummy_video_path = "sample_video.mp4"
    if not Path(dummy_video_path).exists():
        create_dummy_video(dummy_video_path)
            
    print("Uploading video...")
    with open(dummy_video_path, "rb") as f:
        files = {"video": ("sample_video.mp4", f, "video/mp4")}
        data = {"asset_name": "Demo Asset", "interval_sec": 0.5}
        resp = requests.post(f"{API_URL}/register", files=files, data=data)
        
    if resp.status_code != 202:
        print(f"Error registering: {resp.text}")
        sys.exit(1)
        
    result = resp.json()
    asset_id = result["asset_id"]
    print(f"Asset registered with ID: {asset_id}. Status: {result['status']}")
    
    print("Polling for completion...", end="")
    while True:
        try:
            resp = requests.get(f"{API_URL}/assets/{asset_id}")
            if resp.status_code != 200:
                print(f"\nError fetching asset: {resp.text}")
                sys.exit(1)
                
            asset = resp.json()
            status = asset["status"]
            if status == "completed":
                print("\n\n✅ Processing completed!")
                print(f"Frame Count: {asset['frame_count']}")
                print("First 3 Frame URIs:")
                for frame in asset["frames"][:3]:
                    print(f" - {frame['frame_path']}")
                    
                print(f"Blockchain Tx Hash: {asset['blockchain_tx_hash']}")
                print(f"Explorer URL: {asset['blockchain_explorer_url']}")
                break
            elif status == "failed":
                print(f"\n❌ Processing failed: {asset.get('processing_error')}")
                break
                
            print(".", end="", flush=True)
            time.sleep(2)
        except requests.exceptions.ConnectionError:
            print("\nCannot connect to server. Is it running?")
            sys.exit(1)

if __name__ == "__main__":
    try:
        run_demo()
    except Exception as e:
        print(f"Error: {e}")
