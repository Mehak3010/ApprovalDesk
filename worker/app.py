"""FastAPI worker: parses uploaded documents in a process pool.

Endpoints
  GET  /health          liveness for both humans and orchestrators
  POST /process         multipart (document_ref + file) -> {job_id, status}
  GET  /jobs/{job_id}   poll a job -> {status, result}

Every endpoint except /health requires a JWT issued by Django with the right
scope (process:write for /process, process:read for /jobs).
"""

import logging
import os
from contextlib import asynccontextmanager

from fastapi import Depends, FastAPI, File, Form, HTTPException, UploadFile

from .auth import require_scope
from .jobs import job_store, run_job, shutdown_executor

logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(name)s %(message)s")
logger = logging.getLogger("approvaldesk.worker")

MAX_UPLOAD_SIZE = int(os.environ.get("MAX_UPLOAD_SIZE", str(5 * 1024 * 1024)))
ALLOWED_EXT = [
    e.strip().lower()
    for e in os.environ.get("ALLOWED_UPLOAD_EXTENSIONS", ".csv,.pdf,.txt").split(",")
    if e.strip()
]


@asynccontextmanager
async def lifespan(_app):
    logger.info("worker starting (allowed=%s, max_size=%s)", ALLOWED_EXT, MAX_UPLOAD_SIZE)
    yield
    shutdown_executor()


app = FastAPI(title="ApprovalDesk Worker", version="1.0.0", lifespan=lifespan)


@app.get("/health")
def health():
    return {"status": "ok", "service": "worker"}


@app.post("/process")
async def process(
    document_ref: str = Form(...),
    file: UploadFile = File(...),
    _payload=Depends(require_scope("process:write")),
):
    name = file.filename or "upload"
    ext = os.path.splitext(name)[1].lower()
    if ext not in ALLOWED_EXT:
        raise HTTPException(status_code=415, detail=f"unsupported file type: {ext or 'unknown'}")

    data = await file.read()
    if not data:
        raise HTTPException(status_code=400, detail="empty file")
    if len(data) > MAX_UPLOAD_SIZE:
        raise HTTPException(status_code=413, detail="file too large")

    job_id = job_store.create(document_ref, name)
    run_job(job_id, data, name)
    logger.info("accepted job job_id=%s document_ref=%s bytes=%s", job_id, document_ref, len(data))
    return {"job_id": job_id, "status": "queued"}


@app.get("/jobs/{job_id}")
def get_job(job_id: str, _payload=Depends(require_scope("process:read"))):
    job = job_store.get(job_id)
    if job is None:
        raise HTTPException(status_code=404, detail="unknown job")
    return job
