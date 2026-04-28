# SentinelMark MVP Documentation

This document describes the SentinelMark MVP demo and production-ready baseline.

## Project Structure

```
sentinelmark/
├── app/
│   ├── api/                  # FastAPI routes and API entrypoint
│   ├── services/             # Fingerprinting, detection, FAISS integration
│   ├── core/                 # Configuration, logging, database setup
│   └── models/               # Data models and schemas
├── frontend/                 # User interface
│   └── dashboard.py          # Streamlit dashboard
├── scripts/                  # Demo and utility scripts
│   ├── run_mvp.py            # Start the backend and dashboard together
│   ├── test_api.py           # API end-to-end tests
│   ├── preload_demo_index.py # Build the demo FAISS index for fast startup
│   └── generate_demo_data.py # Generates sample video data
├── data/
│   ├── uploads/              # Uploaded video files
│   ├── samples/              # Demo sample videos
│   └── faiss_index/          # Persistent FAISS index files
├── docs/                     # Documentation and manuals
├── requirements.txt          # Python dependencies
└── .env                      # Environment variables for configuration
```

## How to Run

1. Install dependencies:

```bash
pip install -r requirements.txt
```

2. Start the demo system:

```bash
python scripts/run_mvp.py
```

3. Open the dashboard:

- http://localhost:8501

4. View API docs:

- http://localhost:8000/docs

## Demo Features

- Upload original video content
- Scan new videos for piracy detection
- Visual similarity score and risk level
- Persistent FAISS index for fast search
- Structured API responses and validation

## Notes

- The dashboard lives in `frontend/dashboard.py`
- The API entrypoint is now `app/api/mvp_api.py`
- Demo data is preloaded by `scripts/preload_demo_index.py`
- This repository contains a production-ready MVP baseline for hackathon demos
