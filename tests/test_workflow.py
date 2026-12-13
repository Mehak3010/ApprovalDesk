"""Workflow lifecycle and audit-log tests."""

import pytest
from django.urls import reverse

from approvals import services
from approvals.models import AuditLog, RequestStatus


@pytest.mark.django_db
def test_submit_moves_draft_to_submitted_and_logs(requester, make_request):
    req = make_request(requester)
    services.transition(req, requester, RequestStatus.SUBMITTED, AuditLog.Action.SUBMITTED)
    req.refresh_from_db()
    assert req.status == RequestStatus.SUBMITTED
    log = AuditLog.objects.get(request=req)
    assert log.from_status == RequestStatus.DRAFT
    assert log.to_status == RequestStatus.SUBMITTED
    assert log.actor == requester


@pytest.mark.django_db
def test_illegal_transition_is_rejected(requester, make_request):
    req = make_request(requester)
    with pytest.raises(ValueError):
        services.transition(req, requester, RequestStatus.APPROVED, AuditLog.Action.APPROVED)


@pytest.mark.django_db
def test_approve_then_no_further_transition(approver, requester, make_request):
    req = make_request(requester, status=RequestStatus.SUBMITTED)
    services.transition(req, approver, RequestStatus.APPROVED, AuditLog.Action.APPROVED)
    req.refresh_from_db()
    assert req.status == RequestStatus.APPROVED
    with pytest.raises(ValueError):
        services.transition(req, approver, RequestStatus.REJECTED, AuditLog.Action.REJECTED)


@pytest.mark.django_db
def test_submit_view_creates_audit_entry(client, requester, make_request):
    req = make_request(requester)
    client.force_login(requester)
    response = client.post(reverse("approvals:request_submit", args=[req.pk]))
    assert response.status_code == 302
    req.refresh_from_db()
    assert req.status == RequestStatus.SUBMITTED
    assert AuditLog.objects.filter(request=req, action=AuditLog.Action.SUBMITTED).exists()


@pytest.mark.django_db
def test_approver_decision_view_approves(client, approver, requester, make_request):
    req = make_request(requester, status=RequestStatus.SUBMITTED)
    client.force_login(approver)
    client.post(reverse("approvals:request_decision", args=[req.pk]), {"decision": "approve"})
    req.refresh_from_db()
    assert req.status == RequestStatus.APPROVED


@pytest.mark.django_db
def test_approver_decision_view_rejects_with_reason(client, approver, requester, make_request):
    req = make_request(requester, status=RequestStatus.SUBMITTED)
    client.force_login(approver)
    client.post(
        reverse("approvals:request_decision", args=[req.pk]),
        {"decision": "reject", "reason": "Missing receipt"},
    )
    req.refresh_from_db()
    assert req.status == RequestStatus.REJECTED
    log = AuditLog.objects.get(request=req, action=AuditLog.Action.REJECTED)
    assert log.detail == "Missing receipt"


@pytest.mark.django_db
def test_every_status_change_writes_to_audit(approver, requester, make_request):
    req = make_request(requester)
    services.transition(req, requester, RequestStatus.SUBMITTED, AuditLog.Action.SUBMITTED)
    services.transition(req, approver, RequestStatus.UNDER_REVIEW, AuditLog.Action.UNDER_REVIEW)
    services.transition(req, approver, RequestStatus.APPROVED, AuditLog.Action.APPROVED)
    assert AuditLog.objects.filter(request=req).count() == 3
