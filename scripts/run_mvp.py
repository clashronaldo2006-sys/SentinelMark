#!/usr/bin/env python
"""
SentinelMark MVP Runner
Start the complete MVP system
"""

import subprocess
import sys
import time
import signal
import os
from pathlib import Path

def run_command(cmd, name):
    """Run a command in background"""
    print(f"Starting {name}...")
    try:
        process = subprocess.Popen(cmd, shell=True)
        time.sleep(2)  # Wait for startup
        return process
    except Exception as e:
        print(f"Failed to start {name}: {e}")
        return None

def main():
    print("=" * 60)
    print("🎬 SENTINELMARK MVP SYSTEM")
    print("=" * 60)

    processes = []

    try:
        # Check if demo data exists
        if not Path("data/samples/demo_metadata.json").exists():
            print("📁 Demo data not found. Generating...")
            result = subprocess.run([sys.executable, "scripts/generate_demo_data.py"], check=True)
            if result.returncode != 0:
                print("❌ Failed to generate demo data")
                return

        # Preload FAISS index
        print("🔍 Preloading FAISS index...")
        result = subprocess.run([sys.executable, "scripts/preload_demo_index.py"], check=True)
        if result.returncode != 0:
            print("❌ Failed to preload demo index")
            return

        # Start API backend
        api_cmd = f"{sys.executable} app/api/mvp_api.py"
        api_process = run_command(api_cmd, "FastAPI Backend")
        if api_process:
            processes.append(("API", api_process))

        # Start Dashboard
        dashboard_cmd = f"streamlit run frontend/dashboard.py --server.port 8501 --server.address 0.0.0.0"
        dashboard_process = run_command(dashboard_cmd, "Streamlit Dashboard")
        if dashboard_process:
            processes.append(("Dashboard", dashboard_process))

        print("\n" + "=" * 60)
        print("🚀 SYSTEM STARTED SUCCESSFULLY!")
        print("=" * 60)
        print("📊 Services running:")
        print("   • FastAPI Backend: http://localhost:8000")
        print("   • API Docs: http://localhost:8000/docs")
        print("   • Streamlit Dashboard: http://localhost:8501")
        print()
        print("🧪 Test the system:")
        print("   python scripts/test_api.py")
        print()
        print("📚 Demo usage:")
        print("   1. Open dashboard at http://localhost:8501")
        print("   2. Upload a video file")
        print("   3. Scan another video for piracy")
        print()
        print("Press Ctrl+C to stop all services")
        print("=" * 60)

        # Wait for interrupt
        while True:
            time.sleep(1)

    except KeyboardInterrupt:
        print("\n\n🛑 Shutting down services...")
    except Exception as e:
        print(f"\n❌ Error: {e}")
    finally:
        # Clean up processes
        for name, process in processes:
            try:
                print(f"Stopping {name}...")
                if os.name == 'nt':  # Windows
                    process.terminate()
                else:
                    process.send_signal(signal.SIGTERM)
                process.wait(timeout=5)
            except Exception as e:
                print(f"Error stopping {name}: {e}")
                try:
                    process.kill()
                except:
                    pass

        print("✅ All services stopped.")

if __name__ == "__main__":
    main()