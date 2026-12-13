"""Domain services: status transitions, audit logging, JWT issuing, worker calls.

Keeping these out of the views means the rules are testable without HTTP.
"""

import logging
from datetime import UTC, datetime, timedelta

import jwt
import requests
from django.conf import settings

from .models import AuditLog, ParseStatus, RequestStatus

logger = logging.getLogger(__name__)


# The lifecycle is fixed: only these moves are legal.
ALLOWED_TRANSITIONS = {
    RequestStatus.DRAFT: {RequestStatus.SUBMITTED},
    RequestStatus.SUBMITTED: {
        RequestStatus.UNDER_REVIEW,
        RequestStatus.APPROVED,
        RequestStatus.REJECTED,
    },
    RequestStatus.UNDER_REVIEW: {RequestStatus.APPROVED, RequestStatus.REJECTED},
    RequestStatus.APPROVED: set(),
    RequestStatus.REJECTED: set(),
}


class WorkerError(Exception):
    """Raised when the FastAPI worker is unreachable or returns an error."""


def log_action(request_obj, actor, action, from_status="", to_status="", detail=""):
    return AuditLog.objects.create(
        request=request_obj,
        actor=actor if getattr(actor, "is_authenticated", False) else None,
        action=action,
        from_status=from_status or "",
        to_status=to_status or "",
        detail=detail,
    )


def transition(request_obj, actor, new_status, action, detail=""):
    """Apply a status change, but only if the transition is legal.

    Writes one AuditLog row recording who/what/when and the old & new value.
    """
    old = request_obj.status
    if new_status not in ALLOWED_TRANSITIONS.get(old, set()):
        raise ValueError(f"Illegal transition: {old} -> {new_status}")
    request_obj.status = new_status
    request_obj.save(update_fields=["status", "updated_at"])
    log_action(request_obj, actor, action, from_status=old, to_status=new_status, detail=detail)
    return request_obj


# ---------------------------------------------------------------------------
# Service-to-service JWT
# ---------------------------------------------------------------------------
def issue_worker_token(scope="process:write", subject="approvaldesk-web", ttl=None):
    """Issue a short-lived JWT the worker can verify.

    The secret comes from the environment (settings.JWT_SECRET) and is never
    committed. ``scope`` is what the worker checks before doing any work.
    """
    now = datetime.now(UTC)
    lifetime = ttl if ttl is not None else settings.JWT_TTL_SECONDS
    payload = {
        "iss": settings.JWT_ISSUER,
        "aud": settings.JWT_AUDIENCE,
        "sub": subject,
        "iat": int(now.timestamp()),
        "exp": int((now + timedelta(seconds=lifetime)).timestamp()),
        "scope": scope,
    }
    return jwt.encode(payload, settings.JWT_SECRET, algorithm=settings.JWT_ALGORITHM)


# ---------------------------------------------------------------------------
# Worker client
# ---------------------------------------------------------------------------
def submit_document_to_worker(document):
    """POST the file to the worker's /process endpoint. Returns the JSON body."""
    token = issue_worker_token("process:write")
    url = settings.WORKER_BASE_URL.rstrip("/") + "/process"
    document.file.open("rb")
    try:
        files = {
            "file": (
                document.original_name or "upload",
                document.file,
                "application/octet-stream",
            )
        }
        response = requests.post(
            url,
            data={"document_ref": str(document.pk)},
            files=files,
            headers={"Authorization": f"Bearer {token}"},
            timeout=settings.WORKER_TIMEOUT_SECONDS,
        )
    except requests.RequestException as exc:
        raise WorkerError(f"worker unreachable: {exc}") from exc
    finally:
        document.file.close()

    if response.status_code != 200:
        raise WorkerError(f"worker returned {response.status_code}: {response.text[:200]}")
    return response.json()


def fetch_job(job_id):
    token = issue_worker_token("process:read")
    url = settings.WORKER_BASE_URL.rstrip("/") + f"/jobs/{job_id}"
    try:
        response = requests.get(
            url,
            headers={"Authorization": f"Bearer {token}"},
            timeout=settings.WORKER_TIMEOUT_SECONDS,
        )
    except requests.RequestException as exc:
        raise WorkerError(f"worker unreachable: {exc}") from exc
    if response.status_code != 200:
        raise WorkerError(f"worker returned {response.status_code}: {response.text[:200]}")
    return response.json()


# ---------------------------------------------------------------------------
# Document processing state machine
# ---------------------------------------------------------------------------
_JOB_STATUS_MAP = {
    "queued": ParseStatus.QUEUED,
    "running": ParseStatus.RUNNING,
    "done": ParseStatus.DONE,
    "error": ParseStatus.ERROR,
}


def process_document(document):
    """Send a document to the worker. Best-effort: failures are recorded, not raised."""
    try:
        result = submit_document_to_worker(document)
    except WorkerError as exc:
        logger.warning("process_document failed document=%s: %s", document.pk, exc)
        document.parse_status = ParseStatus.ERROR
        document.error = str(exc)
        document.save(update_fields=["parse_status", "error"])
        return False

    document.job_id = result.get("job_id", "")
    document.parse_status = ParseStatus.QUEUED
    document.error = ""
    document.save(update_fields=["job_id", "parse_status", "error"])
    return True


def refresh_document(document):
    """Poll the worker for the job result and update the Document row."""
    if not document.job_id:
        return False
    job = fetch_job(document.job_id)
    status = job.get("status")
    document.parse_status = _JOB_STATUS_MAP.get(status, document.parse_status)
    if status == "done":
        document.parsed_data = job.get("result")
        document.error = ""
    elif status == "error":
        document.error = job.get("error", "")
    document.save(update_fields=["parse_status", "parsed_data", "error"])
    return status == "done"
