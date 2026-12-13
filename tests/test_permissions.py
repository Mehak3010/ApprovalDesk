"""Unit tests for the permission matrix.

These cover every "No" in the README table, plus the positive cases that make
the rules meaningful.
"""

import pytest

from approvals import permissions as perms
from approvals.models import RequestStatus


def test_requester_can_create(requester):
    assert perms.can_create_request(requester) is True


def test_approver_cannot_create(approver):
    assert perms.can_create_request(approver) is False


def test_admin_can_create(admin_user):
    assert perms.can_create_request(admin_user) is True


def test_requester_can_edit_own_draft(requester, make_request):
    req = make_request(requester)
    assert perms.can_edit_request(requester, req) is True


def test_approver_cannot_edit_own_draft(approver, make_request):
    req = make_request(approver)
    assert perms.can_edit_request(approver, req) is False


def test_requester_cannot_edit_others_draft(requester, other_requester, make_request):
    req = make_request(other_requester)
    assert perms.can_edit_request(requester, req) is False


def test_requester_cannot_edit_submitted(requester, make_request):
    req = make_request(requester, status=RequestStatus.SUBMITTED)
    assert perms.can_edit_request(requester, req) is False


def test_approver_cannot_submit_own_request(approver, make_request):
    req = make_request(approver)
    assert perms.can_submit_request(approver, req) is False


def test_requester_can_submit_own_draft(requester, make_request):
    req = make_request(requester)
    assert perms.can_submit_request(requester, req) is True


def test_requester_cannot_view_other_users_request(requester, other_requester, make_request):
    req = make_request(other_requester)
    assert perms.can_view_request(requester, req) is False


def test_approver_can_view_same_department(approver, requester, make_request):
    req = make_request(requester)
    assert perms.can_view_request(approver, req) is True


def test_approver_cannot_view_other_department(other_dept_approver, requester, make_request):
    req = make_request(requester)
    assert perms.can_view_request(other_dept_approver, req) is False


def test_admin_can_view_any_request(admin_user, other_requester, make_request):
    req = make_request(other_requester)
    assert perms.can_view_request(admin_user, req) is True


def test_requester_cannot_view_others_audit_log(requester, other_requester, make_request):
    req = make_request(other_requester)
    assert perms.can_view_audit(requester, req) is False


def test_requester_cannot_decide(requester, make_request):
    req = make_request(requester, status=RequestStatus.SUBMITTED)
    assert perms.can_decide(requester, req) is False


def test_approver_can_decide_same_department(approver, requester, make_request):
    req = make_request(requester, status=RequestStatus.SUBMITTED)
    assert perms.can_decide(approver, req) is True


def test_approver_cannot_decide_other_department(other_dept_approver, requester, make_request):
    req = make_request(requester, status=RequestStatus.SUBMITTED)
    assert perms.can_decide(other_dept_approver, req) is False


def test_approver_cannot_decide_draft(approver, requester, make_request):
    req = make_request(requester, status=RequestStatus.DRAFT)
    assert perms.can_decide(approver, req) is False


def test_admin_can_decide_any(admin_user, other_requester, make_request):
    req = make_request(other_requester, status=RequestStatus.SUBMITTED)
    assert perms.can_decide(admin_user, req) is True


@pytest.mark.parametrize("fixture", ["requester", "approver"])
def test_non_admin_cannot_manage_users(request, fixture):
    user = request.getfixturevalue(fixture)
    assert perms.can_manage_users(user) is False


def test_admin_can_manage_users(admin_user):
    assert perms.can_manage_users(admin_user) is True
