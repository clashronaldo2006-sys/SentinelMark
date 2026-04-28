#!/usr/bin/env python
"""
SentinelMark MVP Dashboard - Streamlit UI
Simple interface for uploading and scanning videos
"""

import time
import requests
import streamlit as st
from pathlib import Path
from typing import Dict, Any

# API configuration
API_BASE_URL = "http://localhost:8000"

st.set_page_config(
    page_title="SentinelMark - Piracy Detection",
    page_icon="🎬",
    layout="wide"
)

def upload_file(file_path: str, asset_name: str) -> Dict[str, Any]:
    """Upload a file to the API"""
    try:
        with st.spinner("Uploading file..."):
            with open(file_path, "rb") as f:
                files = {"video": (Path(file_path).name, f, "video/mp4")}
                data = {"asset_name": asset_name}
                response = requests.post(f"{API_BASE_URL}/upload", files=files, data=data, timeout=300)
                return response.json()
    except requests.exceptions.Timeout:
        return {"error": "Upload timed out. File may be too large."}
    except requests.exceptions.ConnectionError:
        return {"error": "Cannot connect to API. Make sure the backend is running."}
    except Exception as e:
        return {"error": str(e)}

def scan_file(file_path: str) -> Dict[str, Any]:
    """Scan a file using the API"""
    data = {"url_or_path": file_path}
    try:
        response = requests.post(f"{API_BASE_URL}/scan", json=data, timeout=300)
        response.raise_for_status()
        return response.json()
    except requests.exceptions.Timeout as e:
        raise RuntimeError("Scan timed out. Video may be too long.") from e
    except requests.exceptions.ConnectionError as e:
        raise ConnectionError("Cannot connect to backend. Make sure API is running.") from e
    except requests.exceptions.HTTPError as e:
        raise RuntimeError(f"Scan request failed: {response.status_code}") from e
    except Exception as e:
        raise RuntimeError(str(e)) from e

def get_results() -> Dict[str, Any]:
    """Get current results from API"""
    try:
        response = requests.get(f"{API_BASE_URL}/results")
        return response.json()
    except Exception as e:
        return {"error": str(e)}

def main():
    st.title("🎬 SentinelMark - Media Piracy Detection")
    st.markdown("Upload original content and scan for piracy with AI-powered detection")

    # Sidebar for navigation
    st.sidebar.header("Navigation")
    page = st.sidebar.radio("Choose action:", ["Upload Content", "Scan for Piracy", "View Results"])
    demo_mode = st.sidebar.checkbox("🎬 Demo Mode", value=True)

    if demo_mode:
        st.sidebar.success("🎬 Demo Mode Active")
        st.sidebar.markdown(
            """
            1. Upload original content  
            2. Switch to Scan  
            3. Upload suspected file  
            """,
            unsafe_allow_html=True,
        )

    # Health check
    try:
        health = requests.get(f"{API_BASE_URL}/health").json()
        st.sidebar.success(f"API Status: {health['status']}")
        st.sidebar.info(f"Indexed: {health['faiss_indexed']} vectors")
        st.sidebar.info(f"Assets: {health['uploaded_assets']}")
    except:
        st.sidebar.error("API not running. Start with: python app/api/mvp_api.py")

    if page == "Upload Content":
        st.header("📤 Upload Original Content")

        st.markdown("Upload your original video content to build the detection database.")

        uploaded_file = st.file_uploader("Choose a video file", type=["mp4", "avi", "mov", "mkv"])
        asset_name = st.text_input("Asset Name", placeholder="e.g., My Movie Trailer")

        if st.button("Upload & Index", type="primary"):
            if uploaded_file and asset_name:
                status_placeholder = st.empty()
                status_placeholder.info("Indexing in progress...")
                with st.spinner("Uploading and indexing..."):
                    # Save uploaded file temporarily
                    temp_path = f"temp_{uploaded_file.name}"
                    with open(temp_path, "wb") as f:
                        f.write(uploaded_file.getvalue())

                    result = upload_file(temp_path, asset_name)

                    # Clean up temp file
                    Path(temp_path).unlink(missing_ok=True)

                if "error" in result:
                    status_placeholder.error(f"Upload failed: {result['error']}")
                else:
                    status_placeholder.success("✅ Upload complete — indexing complete!")
                    st.success("🎉 Content registered successfully.")
                    st.json(result)
            else:
                st.warning("Please provide both a file and asset name.")

    elif page == "Scan for Piracy":
        st.header("🔍 Scan for Piracy")

        st.markdown("Scan a video file to detect if it matches any uploaded original content.")

        scan_file_obj = st.file_uploader("Choose file to scan", type=["mp4", "avi", "mov", "mkv"])

        if st.button("Scan Video", type="primary"):
            if scan_file_obj:
                status_placeholder = st.empty()
                status_placeholder.info("Initializing detection...")
                with st.spinner("Initializing detection..."):
                    time.sleep(0.5)

                status_placeholder.info("🔍 Extracting frames...")
                time.sleep(0.5)

                status_placeholder.info("🧠 Generating embeddings...")
                time.sleep(0.5)

                status_placeholder.info("⚡ Running similarity search...")
                time.sleep(0.5)

                try:
                    temp_path = f"scan_{scan_file_obj.name}"
                    with open(temp_path, "wb") as f:
                        f.write(scan_file_obj.getvalue())

                    result = scan_file(temp_path)
                except Exception as e:
                    status_placeholder.error("⚠️ Cannot connect to backend. Make sure API is running.")
                    Path(temp_path).unlink(missing_ok=True)
                    st.stop()
                finally:
                    Path(temp_path).unlink(missing_ok=True)

                similarity_score = result.get("similarity_score", 0)
                risk_level = result.get("risk_level", "UNKNOWN")
                matched_file = result.get("matched_file", "None")
                processing_time = result.get("processing_time", 0)

                if risk_level == "HIGH":
                    badge = "🔴 HIGH"
                    status_placeholder.error("🚨 Match found — high confidence piracy detected")
                elif risk_level == "MEDIUM":
                    badge = "🟠 MEDIUM"
                    status_placeholder.warning("⚠️ Match found — possible piracy")
                else:
                    badge = "🟢 LOW"
                    status_placeholder.success("✅ No significant match found")

                st.markdown("### 📊 Detection Summary")
                with st.container():
                    st.markdown(
                        """
                        <style>
                        .card {
                            padding: 20px;
                            border-radius: 12px;
                            background-color: #111;
                            border: 1px solid #333;
                        }
                        </style>
                        """,
                        unsafe_allow_html=True,
                    )
                    st.markdown('<div class="card">', unsafe_allow_html=True)

                    col1, col2, col3 = st.columns(3)
                    col1.metric("Similarity", f"{similarity_score:.2f}")
                    col2.metric("Risk Level", badge)
                    col3.metric("Matched File", matched_file)

                    st.progress(min(max(similarity_score, 0.0), 1.0))
                    st.markdown('</div>', unsafe_allow_html=True)

                if similarity_score > 0.8:
                    st.markdown("💡 **Interpretation:** Strong match detected — highly likely piracy.")
                elif similarity_score > 0.6:
                    st.markdown("💡 **Interpretation:** Partial similarity — possible reuse.")
                else:
                    st.markdown("💡 **Interpretation:** No significant similarity detected.")

                with st.expander("Scan Details"):
                    st.json(result)
            else:
                st.warning("Please select a file to scan.")

    elif page == "View Results":
        st.header("📊 System Status & Results")

        results = get_results()

        if "error" in results:
            st.error(f"Failed to get results: {results['error']}")
        else:
            col1, col2 = st.columns(2)

            with col1:
                st.subheader("📈 System Stats")
                st.metric("FAISS Index Size", results.get("faiss_index_size", 0))
                st.metric("Total Assets", results.get("total_assets", 0))

            with col2:
                st.subheader("📋 Uploaded Assets")
                assets = results.get("uploaded_assets", [])
                if assets:
                    for asset in assets:
                        with st.expander(f"🎬 {asset['name']}"):
                            st.write(f"**Filename:** {asset['filename']}")
                            st.write(f"**Frames:** {asset['frames_count']}")
                            st.write(f"**Indexed:** {asset['indexed_frames']}")
                            st.write(f"**Processing Time:** {asset['processing_time']:.1f}s")
                else:
                    st.info("No assets uploaded yet.")

    # Footer
    st.markdown("---")
    st.markdown("*SentinelMark MVP - AI-Powered Media Piracy Detection*")

if __name__ == "__main__":
    main()