"""Shared fixtures for the ApprovalDesk test suite."""

import pytest
from django.contrib.auth import get_user_model
from django.contrib.auth.models import Group

from accounts import roles
from accounts.models import Department
from approvals.models import Request, RequestStatus

PASSWORD = "pw-12345"


@pytest.fixture(autouse=True)
def _clear_cache():
    """Keep the cache-backed rate limiter from leaking between tests."""
    from django.core.cache import cache

    cache.clear()
    yield
    cache.clear()


@pytest.fixture
def media_root(tmp_path, settings):
    settings.MEDIA_ROOT = tmp_path
    return tmp_path


@pytest.fixture
def departments(db):
    return {name: Department.objects.create(name=name) for name in ["Finance", "Procurement"]}


def _make_user(username, department, group=None, superuser=False):
    User = get_user_model()
    if superuser:
        user = User.objects.create_superuser(
            username=username, password=PASSWORD, department=department
        )
    else:
        user = User.objects.create_user(username=username, password=PASSWORD, department=department)
    if group:
        group_obj, _ = Group.objects.get_or_create(name=group)
        user.groups.add(group_obj)
    return user


@pytest.fixture
def requester(departments):
    return _make_user("requester", departments["Finance"], roles.REQUESTER)


@pytest.fixture
def other_requester(departments):
    return _make_user("requester2", departments["Finance"], roles.REQUESTER)


@pytest.fixture
def approver(departments):
    return _make_user("approver", departments["Finance"], roles.APPROVER)


@pytest.fixture
def other_dept_approver(departments):
    return _make_user("approver2", departments["Procurement"], roles.APPROVER)


@pytest.fixture
def admin_user(departments):
    return _make_user("admin", departments["Finance"], roles.ADMIN, superuser=True)


@pytest.fixture
def make_request(departments):
    def _make(user, status=RequestStatus.DRAFT, department=None, title="Test request"):
        return Request.objects.create(
            requester=user,
            department=department or user.department,
            title=title,
            amount="10.00",
            status=status,
        )

    return _make
