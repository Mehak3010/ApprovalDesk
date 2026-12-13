"""Security tests: CSRF, hardening headers, upload validation and rate limits."""

import pytest
from django.core.files.uploadedfile import SimpleUploadedFile
from django.test import Client
from django.urls import reverse

from approvals import services
from approvals.forms import DocumentForm


def test_hardening_headers_present(client):
    response = client.get(reverse("login"))
    assert "Content-Security-Policy" in response
    assert response["X-Frame-Options"] == "DENY"
    assert response["X-Content-Type-Options"] == "nosniff"
    assert response["Referrer-Policy"] == "same-origin"


def test_session_cookie_is_httponly(settings):
    assert settings.SESSION_COOKIE_HTTPONLY is True


def test_csrf_cookie_is_samesite_lax(settings):
    assert settings.CSRF_COOKIE_SAMESITE == "Lax"


@pytest.mark.django_db
def test_post_without_csrf_token_is_rejected(requester, make_request):
    req = make_request(requester)
    strict = Client(enforce_csrf_checks=True)
    strict.force_login(requester)
    response = strict.post(reverse("approvals:request_submit", args=[req.pk]))
    assert response.status_code == 403


@pytest.mark.django_db
def test_forms_render_csrf_token(client, requester, make_request):
    req = make_request(requester)
    client.force_login(requester)
    html = client.get(reverse("approvals:request_detail", args=[req.pk])).content.decode()
    assert "csrfmiddlewaretoken" in html


def test_document_form_rejects_disallowed_extension():
    form = DocumentForm(
        files={
            "file": SimpleUploadedFile("evil.exe", b"MZ", content_type="application/octet-stream")
        }
    )
    assert form.is_valid() is False
    assert "Unsupported file type" in form.errors["file"][0]


def test_document_form_rejects_content_type_mismatch():
    form = DocumentForm(
        files={
            "file": SimpleUploadedFile("invoice.csv", b"a,b\n1,2\n", content_type="application/pdf")
        }
    )
    assert form.is_valid() is False


def test_document_form_rejects_oversize(settings):
    settings.MAX_UPLOAD_SIZE = 4
    form = DocumentForm(
        files={"file": SimpleUploadedFile("big.csv", b"a,b\n1,2\n3,4\n", content_type="text/csv")}
    )
    assert form.is_valid() is False
    assert "too large" in form.errors["file"][0]


def test_document_form_accepts_valid_csv():
    form = DocumentForm(
        files={
            "file": SimpleUploadedFile(
                "ok.csv", b"vendor,amount\nAcme,10\n", content_type="text/csv"
            )
        }
    )
    assert form.is_valid() is True


@pytest.mark.django_db
def test_login_endpoint_is_rate_limited(client, settings):
    settings.RATELIMIT_LOGIN = "3/m"
    url = reverse("login")
    for _ in range(3):
        assert client.post(url, {"username": "nobody", "password": "wrong"}).status_code == 200
    assert client.post(url, {"username": "nobody", "password": "wrong"}).status_code == 429


@pytest.mark.django_db
def test_upload_endpoint_is_rate_limited(
    client, requester, make_request, settings, media_root, monkeypatch
):
    settings.RATELIMIT_UPLOAD = "2/m"
    req = make_request(requester)
    client.force_login(requester)
    monkeypatch.setattr(services, "process_document", lambda document: True)
    url = reverse("approvals:request_upload", args=[req.pk])
    payload = {
        "file": SimpleUploadedFile("ok.csv", b"vendor,amount\nAcme,10\n", content_type="text/csv")
    }
    for _ in range(2):
        assert client.post(url, payload).status_code == 302
    assert client.post(url, payload).status_code == 429
