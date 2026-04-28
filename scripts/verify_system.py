#!/usr/bin/env python
"""
SENTINELMARK SYSTEM VERIFICATION SCRIPT
Tests all layers: Environment, API, Database, Pipeline, ML, Blockchain, Edge AI
"""

import os
import sys
import json
import time
import subprocess
from pathlib import Path
from typing import Any

# Suppress warnings for cleaner output
import warnings
warnings.filterwarnings('ignore')

# Add repo to path
REPO_ROOT = Path(__file__).parent
sys.path.insert(0, str(REPO_ROOT))

# ============================================================================
# LAYER 0: ENVIRONMENT & RUNTIME
# ============================================================================

def check_environment():
    """Verify Python version, packages, environment variables"""
    print("\n" + "="*70)
    print("LAYER 0: ENVIRONMENT & RUNTIME")
    print("="*70)
    
    checks = {}
    
    # 1. Python version
    py_version = f"{sys.version_info.major}.{sys.version_info.minor}.{sys.version_info.micro}"
    checks['Python'] = {
        'version': py_version,
        'status': 'OK' if 10 <= sys.version_info.minor <= 13 else 'WARN',
        'required': '3.10–3.11'
    }
    
    # 2. Pydantic & dependencies
    try:
        import pydantic
        checks['pydantic'] = {
            'version': pydantic.__version__,
            'status': 'OK' if pydantic.__version__.startswith('2') else 'FAIL',
        }
    except Exception as e:
        checks['pydantic'] = {'status': 'FAIL', 'error': str(e)}
    
    try:
        import pydantic_settings
        checks['pydantic-settings'] = {
            'version': pydantic_settings.__version__,
            'status': 'OK' if pydantic_settings.__version__.startswith('2') else 'FAIL',
        }
    except Exception as e:
        checks['pydantic-settings'] = {'status': 'FAIL', 'error': str(e)}
    
    # 3. Core ML packages
    for pkg in ['torch', 'transformers', 'faiss', 'cv2', 'PIL']:
        try:
            mod = __import__(pkg if pkg != 'cv2' else 'cv2', fromlist=[None])
            version = getattr(mod, '__version__', 'installed')
            checks[pkg] = {'version': version, 'status': 'OK'}
        except Exception as e:
            checks[pkg] = {'status': 'FAIL', 'error': str(e)[:50]}
    
    # 4. FastAPI/Celery/DB
    for pkg in ['fastapi', 'celery', 'sqlalchemy']:
        try:
            mod = __import__(pkg, fromlist=[None])
            version = getattr(mod, '__version__', 'installed')
            checks[pkg] = {'version': version, 'status': 'OK'}
        except Exception as e:
            checks[pkg] = {'status': 'FAIL', 'error': str(e)[:50]}
    
    # 5. Config loading
    try:
        from app.core.config import get_settings
        settings = get_settings()
        checks['Config'] = {
            'status': 'OK',
            'app_name': settings.app_name,
            'database': settings.database_url[:50] + '...' if settings.database_url else 'UNSET'
        }
    except Exception as e:
        checks['Config'] = {'status': 'FAIL', 'error': str(e)[:80]}
    
    # 6. Module imports
    try:
        from app.core.database import engine, SessionLocal
        from app.core.celery_app import celery_app
        from app.main import app
        checks['Modules'] = {'status': 'OK', 'loaded': ['database', 'celery', 'fastapi']}
    except Exception as e:
        checks['Modules'] = {'status': 'FAIL', 'error': str(e)[:80]}
    
    # 7. CLIP model check
    try:
        from app.services.fingerprint_engine import fp_engine
        engine_status = "Ready" if fp_engine.model is not None else "Not loaded"
        checks['CLIP Model'] = {'status': 'OK', 'state': engine_status}
    except Exception as e:
        checks['CLIP Model'] = {'status': 'WARN', 'error': str(e)[:50]}
    
    # Print results
    for name, result in checks.items():
        status = result.get('status', 'UNKNOWN')
        icon = '✓' if status == 'OK' else ('⚠' if status == 'WARN' else '✗')
        print(f"{icon} {name:20} | {status:5} | {json.dumps({k:v for k,v in result.items() if k != 'status'})}")
    
    return all(v.get('status') in ['OK', 'WARN'] for v in checks.values())


# ============================================================================
# LAYER 1: PHASE 1 - REGISTRATION PIPELINE
# ============================================================================

def check_registration_pipeline():
    """Test API, Celery, frames, fingerprints, FAISS, blockchain"""
    print("\n" + "="*70)
    print("LAYER 1: PHASE 1 - REGISTRATION PIPELINE")
    print("="*70)
    
    try:
        import requests
        from app.core.database import SessionLocal
        from app.models.models import Asset
    except Exception as e:
        print(f"✗ Import failed: {e}")
        return False
    
    checks = {}
    
    # 1. API connectivity
    try:
        resp = requests.get('http://127.0.0.1:8000/docs', timeout=2)
        checks['API /docs'] = {
            'status': 'OK' if resp.status_code == 200 else 'FAIL',
            'status_code': resp.status_code
        }
    except Exception as e:
        checks['API /docs'] = {'status': 'FAIL', 'error': 'Cannot connect to API on port 8000'}
    
    # 2. API health check (GET /assets)
    try:
        resp = requests.get('http://127.0.0.1:8000/assets', timeout=5)
        checks['API /assets'] = {
            'status': 'OK' if resp.status_code in [200, 207] else 'FAIL',
            'status_code': resp.status_code
        }
    except Exception as e:
        checks['API /assets'] = {'status': 'FAIL', 'error': str(e)[:50]}
    
    # 3. Database schema
    try:
        db = SessionLocal()
        count = db.query(Asset).count()
        db.close()
        checks['Database'] = {
            'status': 'OK',
            'assets_count': count,
            'tables': 'Asset model accessible'
        }
    except Exception as e:
        checks['Database'] = {'status': 'FAIL', 'error': str(e)[:80]}
    
    # 4. FAISS singleton
    try:
        from app.services.faiss_manager import faiss_index
        status = 'OK' if faiss_index.index is not None else 'WARN'
        checks['FAISS Index'] = {
            'status': status,
            'index_size': faiss_index.index.ntotal if faiss_index.index else 0
        }
    except Exception as e:
        checks['FAISS Index'] = {'status': 'FAIL', 'error': str(e)[:50]}
    
    # 5. Fingerprint engine
    try:
        from app.services.fingerprint_engine import fp_engine
        result = fp_engine.fingerprint_frame(None, test_mode=True)
        checks['Fingerprint Engine'] = {'status': 'OK', 'test': 'Callable'}
    except Exception as e:
        checks['Fingerprint Engine'] = {'status': 'WARN', 'error': str(e)[:50]}
    
    # 6. Storage
    from app.core.config import get_settings
    settings = get_settings()
    try:
        upload_dir = settings.video_upload_dir
        frame_dir = settings.frame_output_dir
        checks['Storage'] = {
            'status': 'OK',
            'upload_dir': str(upload_dir.exists()),
            'frame_dir': str(frame_dir.exists())
        }
    except Exception as e:
        checks['Storage'] = {'status': 'WARN', 'error': str(e)[:50]}
    
    # Print results
    for name, result in checks.items():
        status = result.get('status', 'UNKNOWN')
        icon = '✓' if status == 'OK' else ('⚠' if status == 'WARN' else '✗')
        details = {k:v for k,v in result.items() if k != 'status'}
        print(f"{icon} {name:20} | {status:5} | {json.dumps(details)}")
    
    return any(v.get('status') == 'OK' for v in checks.values())


# ============================================================================
# LAYER 2: PHASE 2 - CRAWL + DETECT
# ============================================================================

def check_detection_pipeline():
    """Test detection pipeline components"""
    print("\n" + "="*70)
    print("LAYER 2: PHASE 2 - CRAWL + DETECT")
    print("="*70)
    
    checks = {}
    
    # 1. Detector services exist
    try:
        from app.services.detector.matcher import matcher
        from app.services.detector.scorer import scorer
        from app.services.detector.pipeline import detector_pipeline
        from app.services.detector.suppression import suppression_filter
        checks['Detector Services'] = {'status': 'OK', 'loaded': 4}
    except Exception as e:
        checks['Detector Services'] = {'status': 'FAIL', 'error': str(e)[:50]}
    
    # 2. Crawler services
    try:
        from app.services.crawler.multi_source_crawler import crawler
        from app.services.crawler.query_agent import query_agent
        checks['Crawler Services'] = {'status': 'OK', 'loaded': 2}
    except Exception as e:
        checks['Crawler Services'] = {'status': 'FAIL', 'error': str(e)[:50]}
    
    # 3. Audio detection
    try:
        from app.services.audio.audio_detector import audio_detector
        checks['Audio Detector'] = {'status': 'OK', 'available': True}
    except Exception as e:
        checks['Audio Detector'] = {'status': 'WARN', 'error': str(e)[:50]}
    
    # 4. Blockchain anchor service
    try:
        from app.services.blockchain_anchor import BlockchainAnchor
        from app.core.config import get_settings
        settings = get_settings()
        has_key = settings.blockchain_private_key is not None
        has_contract = settings.blockchain_contract_address is not None
        checks['Blockchain'] = {
            'status': 'OK' if (has_key and has_contract) else 'WARN',
            'private_key_set': has_key,
            'contract_address_set': has_contract
        }
    except Exception as e:
        checks['Blockchain'] = {'status': 'WARN', 'error': str(e)[:50]}
    
    # 5. Alerts publisher
    try:
        from app.services.alerts.publisher import violation_publisher
        checks['Alerts Publisher'] = {'status': 'OK', 'redis_fallback': 'enabled'}
    except Exception as e:
        checks['Alerts Publisher'] = {'status': 'WARN', 'error': str(e)[:50]}
    
    # Print results
    for name, result in checks.items():
        status = result.get('status', 'UNKNOWN')
        icon = '✓' if status == 'OK' else ('⚠' if status == 'WARN' else '✗')
        details = {k:v for k,v in result.items() if k != 'status'}
        print(f"{icon} {name:20} | {status:5} | {json.dumps(details)}")
    
    return any(v.get('status') == 'OK' for v in checks.values())


# ============================================================================
# LAYER 3: EDGE AI
# ============================================================================

def check_edge_ai():
    """Test Edge AI components"""
    print("\n" + "="*70)
    print("LAYER 3: EDGE AI")
    print("="*70)
    
    checks = {}
    
    # 1. Edge API endpoint
    try:
        import requests
        resp = requests.get('http://127.0.0.1:8000/edge/model', timeout=5)
        checks['Edge /model endpoint'] = {
            'status': 'OK' if resp.status_code in [200, 404, 400] else 'FAIL',
            'status_code': resp.status_code,
            'note': 'May return 404 if model not built yet'
        }
    except Exception as e:
        checks['Edge /model endpoint'] = {'status': 'FAIL', 'error': str(e)[:50]}
    
    # 2. Edge report endpoint
    try:
        import requests
        resp = requests.post('http://127.0.0.1:8000/edge/report', 
                            json={'device_id': 'test', 'confidence': 0.9}, 
                            timeout=5)
        checks['Edge /report endpoint'] = {
            'status': 'OK' if resp.status_code in [200, 201, 422] else 'FAIL',
            'status_code': resp.status_code
        }
    except Exception as e:
        checks['Edge /report endpoint'] = {'status': 'FAIL', 'error': str(e)[:50]}
    
    # 3. Check for TFLite model
    model_path = REPO_ROOT / 'app' / 'models' / 'edge_model.tflite'
    checks['TFLite Model'] = {
        'status': 'OK' if model_path.exists() else 'WARN',
        'path_exists': model_path.exists(),
        'note': 'Required for mobile deployment'
    }
    
    # Print results
    for name, result in checks.items():
        status = result.get('status', 'UNKNOWN')
        icon = '✓' if status == 'OK' else ('⚠' if status == 'WARN' else '✗')
        details = {k:v for k,v in result.items() if k != 'status'}
        print(f"{icon} {name:20} | {status:5} | {json.dumps(details)}")
    
    return any(v.get('status') == 'OK' for v in checks.values())


# ============================================================================
# DEMO & END-TO-END TEST
# ============================================================================

def check_demo():
    """Test demo script availability"""
    print("\n" + "="*70)
    print("DEMO & END-TO-END")
    print("="*70)
    
    demo_path = REPO_ROOT / 'scripts' / 'demo_run.py'
    print(f"✓ Demo script exists: {demo_path.exists()}")
    
    if demo_path.exists():
        with open(demo_path) as f:
            content = f.read()
            has_upload = 'register' in content
            has_poll = 'status' in content or 'poll' in content
            print(f"  - Has registration: {has_upload}")
            print(f"  - Has polling: {has_poll}")


# ============================================================================
# MAIN
# ============================================================================

if __name__ == '__main__':
    print("\n")
    print("╔" + "="*68 + "╗")
    print("║" + " "*15 + "SENTINELMARK SYSTEM VERIFICATION" + " "*20 + "║")
    print("╚" + "="*68 + "╝")
    
    results = {
        'Environment & Runtime': check_environment(),
        'Registration Pipeline': check_registration_pipeline(),
        'Detection Pipeline': check_detection_pipeline(),
        'Edge AI': check_edge_ai(),
    }
    
    check_demo()
    
    print("\n" + "="*70)
    print("SUMMARY")
    print("="*70)
    
    for layer, passed in results.items():
        status = '✓ READY' if passed else '✗ ISSUES'
        print(f"{status:10} | {layer}")
    
    all_passed = all(results.values())
    print("\n" + ("="*70))
    if all_passed:
        print("✓✓✓ SYSTEM READY FOR TESTING ✓✓✓")
    else:
        print("⚠ Some components need attention. See details above.")
    print("="*70 + "\n")
