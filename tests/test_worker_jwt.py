"""Worker JWT and endpoint tests.

Covers each failure mode the brief asks for: missing, expired, tampered and
wrong-scope tokens, plus the happy path and the Django -> worker interop.
"""

import time

import jwt
import pytest
from fastapi.testclient import TestClient

from worker.app import app
from worker.processing import parse_invoice_csv

SECRET = "test-secret-that-is-long-enough-for-hs256"


def make_token(secret=SECRET, scope="process:write", exp_delta=60, algorithm="HS256"):
    now = int(time.time())
    payload = {
        "iss": "approvaldesk-django",
        "aud": "approvaldesk-worker",
        "sub": "approvaldesk-web",
        "iat": now,
        "exp": now + exp_delta,
        "scope": scope,
    }
    return jwt.encode(payload, secret, algorithm=algorithm)


def bearer(token):
    return {"Authorization": f"Bearer {token}"}


@pytest.fixture
def client(monkeypatch):
    monkeypatch.setenv("JWT_SECRET", SECRET)
    with TestClient(app) as test_client:
        yield test_client


def _inline_run(job_id, data, filename):
    from worker.jobs import job_store

    try:
        job_store.update(job_id, status="done", result=parse_invoice_csv(data))
    except Exception as exc:  # noqa: BLE001
        job_store.update(job_id, status="error", error=str(exc))


def test_health_needs_no_token(client):
    assert client.get("/health").status_code == 200


def test_process_rejects_missing_token(client):
    response = client.post(
        "/process",
        data={"document_ref": "1"},
        files={"file": ("invoice.csv", b"a,b\n1,2\n", "text/csv")},
    )
    assert response.status_code == 401


def test_process_rejects_expired_token(client):
    response = client.post(
        "/process",
        data={"document_ref": "1"},
        files={"file": ("invoice.csv", b"a,b\n1,2\n", "text/csv")},
        headers=bearer(make_token(exp_delta=-10)),
    )
    assert response.status_code == 401


def test_process_rejects_tampered_token(client):
    response = client.post(
        "/process",
        data={"document_ref": "1"},
        files={"file": ("invoice.csv", b"a,b\n1,2\n", "text/csv")},
        headers=bearer(make_token(secret="not-the-secret")),
    )
    assert response.status_code == 401


def test_process_rejects_wrong_scope(client):
    response = client.post(
        "/process",
        data={"document_ref": "1"},
        files={"file": ("invoice.csv", b"a,b\n1,2\n", "text/csv")},
        headers=bearer(make_token(scope="process:read")),
    )
    assert response.status_code == 403


def test_process_rejects_disallowed_extension(client):
    response = client.post(
        "/process",
        data={"document_ref": "1"},
        files={"file": ("notes.exe", b"MZ", "application/octet-stream")},
        headers=bearer(make_token()),
    )
    assert response.status_code == 415


def test_process_accepts_valid_token_and_job_completes(client, monkeypatch):
    monkeypatch.setattr("worker.app.run_job", _inline_run)
    response = client.post(
        "/process",
        data={"document_ref": "42"},
        files={"file": ("invoice.csv", b"vendor,amount\nAcme,10\nAcme,5\n", "text/csv")},
        headers=bearer(make_token()),
    )
    assert response.status_code == 200
    job_id = response.json()["job_id"]

    job = client.get(f"/jobs/{job_id}", headers=bearer(make_token(scope="process:read")))
    assert job.status_code == 200
    body = job.json()
    assert body["status"] == "done"
    assert body["result"]["rows"] == 2
    assert body["result"]["total_amount"] == "15"


def test_jobs_unknown_id_returns_404(client):
    response = client.get("/jobs/does-not-exist", headers=bearer(make_token(scope="process:read")))
    assert response.status_code == 404


def test_jobs_rejects_wrong_scope(client):
    response = client.get("/jobs/whatever", headers=bearer(make_token(scope="process:write")))
    assert response.status_code == 403


@pytest.mark.django_db
def test_django_issued_token_is_accepted_by_worker(client):
    """The strongest interop proof: a token minted by Django passes verification."""
    from django.test import override_settings

    from approvals.services import issue_worker_token

    with override_settings(
        JWT_SECRET=SECRET,
        JWT_ISSUER="approvaldesk-django",
        JWT_AUDIENCE="approvaldesk-worker",
    ):
        token = issue_worker_token("process:read")

    # 404 (not 401/403) proves the signature, expiry, issuer, audience and scope all passed.
    response = client.get("/jobs/nope", headers=bearer(token))
    assert response.status_code == 404


def test_parse_invoice_csv_aggregates_by_vendor():
    data = b"vendor,amount\nAcme,100\nAcme,50\nGlobex,25\n"
    result = parse_invoice_csv(data)
    assert result["rows"] == 3
    assert result["total_amount"] == "175"
    assert result["vendor_count"] == 2
    assert result["vendors"]["Acme"] == {"count": 2, "total": "150"}
