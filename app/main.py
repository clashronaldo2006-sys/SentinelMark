from __future__ import annotations

import time
import logging

from fastapi import FastAPI, Request
from fastapi.responses import JSONResponse

from app.api.detection_routes import router as detection_router
from app.api.edge_routes import router as edge_router
from app.api.routes import router
from app.core.logging import setup_logging

setup_logging()
logger = logging.getLogger(__name__)

app = FastAPI(title="SentinelMark API")

@app.middleware("http")
async def log_requests(request: Request, call_next):
    start_time = time.time()
    response = await call_next(request)
    process_time = time.time() - start_time
    logger.info("Request processed", extra={"path": request.url.path, "method": request.method, "duration": process_time, "status_code": response.status_code})
    return response

app.include_router(router)
app.include_router(detection_router)
app.include_router(edge_router)
