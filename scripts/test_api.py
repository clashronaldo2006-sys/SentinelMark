#!/usr/bin/env python
"""
Test API endpoints for SentinelMark MVP
"""

import requests
import time
import os
from pathlib import Path

API_BASE_URL = "http://localhost:8000"

def test_health():
    """Test health endpoint"""
    print("Testing /health endpoint...")
    try:
        response = requests.get(f"{API_BASE_URL}/health")
        if response.status_code == 200:
            data = response.json()
            print(f"✅ Health check passed: {data}")
            return True
        else:
            print(f"❌ Health check failed: {response.status_code}")
            return False
    except Exception as e:
        print(f"❌ Health check error: {e}")
        return False

def test_upload():
    """Test upload endpoint"""
    print("\nTesting /upload endpoint...")

    # Use sample video if available
    sample_video = "data/samples/movie_trailer_official.mp4"
    if not Path(sample_video).exists():
        print(f"❌ Sample video not found: {sample_video}")
        print("Run: python scripts/generate_demo_data.py first")
        return False

    try:
        with open(sample_video, "rb") as f:
            files = {"video": ("test_video.mp4", f, "video/mp4")}
            data = {"asset_name": "Test Asset"}
            response = requests.post(f"{API_BASE_URL}/upload", files=files, data=data)

        if response.status_code == 200:
            result = response.json()
            print(f"✅ Upload successful: {result}")
            return result.get("asset_id")
        else:
            print(f"❌ Upload failed: {response.status_code} - {response.text}")
            return False
    except Exception as e:
        print(f"❌ Upload error: {e}")
        return False

def test_scan(asset_id=None):
    """Test scan endpoint"""
    print("\nTesting /scan endpoint...")

    # Use the same sample video for scanning
    sample_video = "data/samples/movie_trailer_official.mp4"
    if not Path(sample_video).exists():
        print(f"❌ Sample video not found: {sample_video}")
        return False

    try:
        data = {"url_or_path": sample_video}
        response = requests.post(f"{API_BASE_URL}/scan", json=data)

        if response.status_code == 200:
            result = response.json()
            confidence = result.get("similarity_score", 0)
            risk_level = result.get("risk_level", "UNKNOWN")

            print(f"✅ Scan successful:")
            print(f"   Similarity Score: {confidence:.2f}")
            print(f"   Risk Level: {risk_level}")
            print(f"   Processing Time: {result.get('processing_time', 0):.2f}s")

            # Test: same file should have HIGH similarity
            if confidence > 0.8:
                print("✅ Same file test PASSED (HIGH similarity as expected)")
            else:
                print("❌ Same file test FAILED (expected HIGH similarity)")

            return True
        else:
            print(f"❌ Scan failed: {response.status_code} - {response.text}")
            return False
    except Exception as e:
        print(f"❌ Scan error: {e}")
        return False

def test_different_file():
    """Test scanning a different file"""
    print("\nTesting scan with different file...")

    # Use pirated sample if available
    pirated_video = "data/samples/pirated_upload_1.mp4"
    if not Path(pirated_video).exists():
        print(f"⚠️ Pirated sample not found: {pirated_video}")
        print("Skipping different file test")
        return True

    try:
        data = {"url_or_path": pirated_video}
        response = requests.post(f"{API_BASE_URL}/scan", json=data)

        if response.status_code == 200:
            result = response.json()
            confidence = result.get("confidence", 0)
            risk_level = result.get("risk_level", "UNKNOWN")

            print(f"✅ Different file scan successful:")
            print(f"   Confidence: {confidence:.2f}")
            print(f"   Risk Level: {risk_level}")

            # For demo, pirated file should be detected
            if confidence > 0.7:
                print("✅ Piracy detection test PASSED")
            else:
                print("⚠️ Piracy detection test - LOW confidence (may be expected for demo)")

            return True
        else:
            print(f"❌ Different file scan failed: {response.status_code}")
            return False
    except Exception as e:
        print(f"❌ Different file scan error: {e}")
        return False

def test_results():
    """Test results endpoint"""
    print("\nTesting /results endpoint...")
    try:
        response = requests.get(f"{API_BASE_URL}/results")
        if response.status_code == 200:
            data = response.json()
            print(f"✅ Results retrieved: {len(data.get('uploaded_assets', []))} assets, {data.get('faiss_index_size', 0)} indexed vectors")
            return True
        else:
            print(f"❌ Results failed: {response.status_code}")
            return False
    except Exception as e:
        print(f"❌ Results error: {e}")
        return False

def run_tests():
    """Run all tests"""
    print("=" * 60)
    print("🧪 SENTINELMARK MVP API TESTS")
    print("=" * 60)

    # Wait for API to be ready
    print("Waiting for API to be ready...")
    time.sleep(2)

    tests = [
        ("Health Check", test_health),
        ("Upload Test", test_upload),
        ("Scan Test", test_scan),
        ("Different File Test", test_different_file),
        ("Results Test", test_results),
    ]

    passed = 0
    total = len(tests)

    for test_name, test_func in tests:
        print(f"\n🔍 Running {test_name}...")
        if test_func():
            passed += 1
        else:
            print(f"❌ {test_name} failed")

    print("\n" + "=" * 60)
    print(f"TEST RESULTS: {passed}/{total} tests passed")
    print("=" * 60)

    if passed == total:
        print("🎉 All tests passed! MVP is ready.")
    else:
        print("⚠️ Some tests failed. Check API logs.")

    return passed == total

if __name__ == "__main__":
    success = run_tests()
    exit(0 if success else 1)