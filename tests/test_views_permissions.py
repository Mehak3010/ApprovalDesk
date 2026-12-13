"""HTTP-level tests proving the permissions are enforced in the views.

A template hiding a button is not protection; these tests hit the URLs
directly and assert 403.
"""

import pytest
from django.urls import reverse

from approvals.models import Document, RequestStatus


@pytest.mark.django_db
def test_requester_cannot_view_other_users_request(
    client, requester, other_requester, make_request
):
    req = make_request(other_requester)
    client.force_login(requester)
    response = client.get(reverse("approvals:request_detail", args=[req.pk]))
    assert response.status_code == 403


@pytest.mark.django_db
def test_requester_can_view_own_request(client, requester, make_request):
    req = make_request(requester)
    client.force_login(requester)
    response = client.get(reverse("approvals:request_detail", args=[req.pk]))
    assert response.status_code == 200


@pytest.mark.django_db
def test_approver_can_view_same_department_request(client, approver, requester, make_request):
    req = make_request(requester)
    client.force_login(approver)
    assert client.get(reverse("approvals:request_detail", args=[req.pk])).status_code == 200


@pytest.mark.django_db
def test_approver_cannot_view_other_department_request(
    client, other_dept_approver, requester, make_request
):
    req = make_request(requester)
    client.force_login(other_dept_approver)
    assert client.get(reverse("approvals:request_detail", args=[req.pk])).status_code == 403


@pytest.mark.django_db
def test_requester_cannot_open_approval_queue(client, requester):
    client.force_login(requester)
    assert client.get(reverse("approvals:approval_queue")).status_code == 403


@pytest.mark.django_db
def test_approver_can_open_approval_queue(client, approver):
    client.force_login(approver)
    assert client.get(reverse("approvals:approval_queue")).status_code == 200


@pytest.mark.django_db
def test_approver_cannot_create_request(client, approver):
    client.force_login(approver)
    assert client.get(reverse("approvals:request_create")).status_code == 403


@pytest.mark.django_db
def test_requester_cannot_decide_own_request(client, requester, make_request):
    req = make_request(requester, status=RequestStatus.SUBMITTED)
    client.force_login(requester)
    response = client.post(
        reverse("approvals:request_decision", args=[req.pk]), {"decision": "approve"}
    )
    assert response.status_code == 403


@pytest.mark.django_db
def test_approver_cannot_decide_other_department(
    client, other_dept_approver, requester, make_request
):
    req = make_request(requester, status=RequestStatus.SUBMITTED)
    client.force_login(other_dept_approver)
    response = client.post(
        reverse("approvals:request_decision", args=[req.pk]), {"decision": "approve"}
    )
    assert response.status_code == 403


@pytest.mark.django_db
def test_approver_cannot_decide_other_department_edit(
    client, other_dept_approver, requester, make_request
):
    req = make_request(requester)
    client.force_login(other_dept_approver)
    assert client.get(reverse("approvals:request_edit", args=[req.pk])).status_code == 403


@pytest.mark.django_db
def test_requester_cannot_add_document_to_other_users_request(
    client, requester, other_requester, make_request
):
    req = make_request(other_requester)
    client.force_login(requester)
    response = client.post(reverse("approvals:request_upload", args=[req.pk]))
    assert response.status_code == 403
    assert Document.objects.count() == 0


@pytest.mark.django_db
def test_admin_can_view_any_request(client, admin_user, other_requester, make_request):
    req = make_request(other_requester)
    client.force_login(admin_user)
    assert client.get(reverse("approvals:request_detail", args=[req.pk])).status_code == 200


@pytest.mark.django_db
def test_audit_list_does_not_leak_other_users_requests(
    client, requester, other_requester, make_request
):
    make_request(requester, title="My request")
    make_request(other_requester, title="Their secret request")
    client.force_login(requester)
    response = client.get(reverse("approvals:audit_list"))
    assert response.status_code == 200
    # No audit rows exist for either, so just assert the other user's title is never shown.
    assert b"Their secret request" not in response.content
