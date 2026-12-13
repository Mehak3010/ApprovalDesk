"""In-memory job store and the process pool that runs parsing jobs.

Limitation (documented): the store lives in this process, so it is fine for a
single worker instance but not for horizontal scaling. A shared store
(Redis/Postgres) would be the next step.
"""

import logging
import os
import threading
import uuid
from concurrent.futures import ProcessPoolExecutor

from .processing import parse_dispatch

logger = logging.getLogger("approvaldesk.worker")


class JobStore:
    def __init__(self):
        self._jobs = {}
        self._lock = threading.Lock()

    def create(self, document_ref, filename):
        job_id = uuid.uuid4().hex[:12]
        with self._lock:
            self._jobs[job_id] = {
                "job_id": job_id,
                "document_ref": document_ref,
                "filename": filename,
                "status": "queued",
                "result": None,
                "error": None,
            }
        return job_id

    def get(self, job_id):
        with self._lock:
            job = self._jobs.get(job_id)
            return dict(job) if job else None

    def update(self, job_id, **fields):
        with self._lock:
            if job_id in self._jobs:
                self._jobs[job_id].update(fields)


job_store = JobStore()

_executor = None
_executor_lock = threading.Lock()


def get_executor():
    """Lazily create one ProcessPoolExecutor for the whole worker process."""
    global _executor
    if _executor is None:
        with _executor_lock:
            if _executor is None:
                workers = int(os.environ.get("WORKER_PROCESSES", os.cpu_count() or 1))
                _executor = ProcessPoolExecutor(max_workers=workers)
                logger.info("started ProcessPoolExecutor with %s workers", workers)
    return _executor


def _finish(job_id, future):
    try:
        result = future.result()
    except Exception as exc:  # noqa: BLE001 - job failures must not kill the worker
        logger.exception("parse job failed job_id=%s", job_id)
        job_store.update(job_id, status="error", error=str(exc))
    else:
        job_store.update(job_id, status="done", result=result)


def run_job(job_id, data, filename):
    """Submit a parse job and return immediately; the status is polled later."""
    job_store.update(job_id, status="running")
    future = get_executor().submit(parse_dispatch, data, filename)
    future.add_done_callback(lambda f: _finish(job_id, f))


def shutdown_executor():
    global _executor
    if _executor is not None:
        _executor.shutdown(wait=False, cancel_futures=True)
        _executor = None
