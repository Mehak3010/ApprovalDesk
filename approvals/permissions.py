"""Object-level permission checks.

Every rule in the README permission matrix is expressed here so it can be
unit-tested directly and reused by both views and templates. Templates only
decide what to *render*; these functions decide what is *allowed*.
"""

from accounts import roles

from .models import RequestStatus


def _same_department(user, request_obj):
    return (
        user.department_id is not None
        and request_obj.department_id is not None
        and user.department_id == request_obj.department_id
    )


def can_create_request(user):
    """Requester Yes, Approver No, Admin Yes."""
    return roles.is_requester(user) or roles.is_admin(user)


def can_edit_request(user, request_obj):
    """Create and edit **own** Draft: owner or Admin, and only while Draft."""
    if request_obj.status != RequestStatus.DRAFT:
        return False
    if roles.is_admin(user):
        return True
    return roles.is_requester(user) and request_obj.requester_id == user.id


def can_submit_request(user, request_obj):
    """Submit own request. Owner or Admin, and only from Draft."""
    if request_obj.status != RequestStatus.DRAFT:
        return False
    if roles.is_admin(user):
        return True
    return roles.is_requester(user) and request_obj.requester_id == user.id


def can_view_request(user, request_obj):
    """View other users' requests: Requester No, Approver own dept, Admin Yes."""
    if roles.is_admin(user):
        return True
    if request_obj.requester_id == user.id:
        return True
    if roles.is_approver(user) and _same_department(user, request_obj):
        return True
    return False


def can_view_audit(user, request_obj):
    """View audit log: Requester own only, Approver own dept, Admin Yes."""
    # Same visibility rules as viewing the request itself.
    return can_view_request(user, request_obj)


def can_decide(user, request_obj):
    """Approve or reject: Approver own dept, Admin Yes.

    Only Submitted / Under Review requests can be decided.
    """
    if request_obj.status not in {RequestStatus.SUBMITTED, RequestStatus.UNDER_REVIEW}:
        return False
    if roles.is_admin(user):
        return True
    return roles.is_approver(user) and _same_department(user, request_obj)


def can_manage_users(user):
    """Manage users and roles: Admin only."""
    return roles.is_admin(user)
