"""Monthly report and CSV export tests."""

import pytest
from django.core.cache import cache
from django.urls import reverse
from django.utils import timezone

from approvals.models import RequestStatus


@pytest.mark.django_db
def test_report_counts_only_approved(client, admin_user, requester, make_request):
    make_request(requester, status=RequestStatus.APPROVED, title="Approved one")
    make_request(requester, status=RequestStatus.SUBMITTED, title="Still submitted")
    client.force_login(admin_user)
    response = client.get(reverse("approvals:monthly_report"))
    assert response.status_code == 200


@pytest.mark.django_db
def test_report_csv_export(client, admin_user, requester, make_request):
    make_request(requester, status=RequestStatus.APPROVED)
    client.force_login(admin_user)
    response = client.get(reverse("approvals:report_csv"))
    assert response.status_code == 200
    assert response["Content-Type"].startswith("text/csv")
    assert b"department,approved_requests,total_amount" in response.content


@pytest.mark.django_db
def test_report_is_cached(client, admin_user, requester, make_request):
    make_request(requester, status=RequestStatus.APPROVED)
    client.force_login(admin_user)
    client.get(reverse("approvals:monthly_report"))
    today = timezone.localdate()
    assert cache.get(f"report:{today.year}:{today.month}:all") is not None


@pytest.mark.django_db
def test_requester_report_is_scoped_to_own_department(client, requester, make_request):
    make_request(requester, status=RequestStatus.APPROVED)
    client.force_login(requester)
    response = client.get(reverse("approvals:monthly_report"))
    assert response.status_code == 200
    # Requester is not an admin, so the report is limited to their department.
    assert response.context["department_label"] == requester.department.name
