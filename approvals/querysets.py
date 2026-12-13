"""QuerySet builders for the list views.

There is a deliberately naive variant and an optimised variant, so the N+1
before/after can be reproduced on the same code with ``?naive=1``. See the
README "Performance fix" section.
"""

from accounts import roles

from .models import Request, RequestStatus


def my_requests_queryset(user, naive=False):
    qs = Request.objects.filter(requester=user)
    if naive:
        # ORIGINAL (naive): the template touches requester, department and
        # documents.all() per row, producing an N+1 storm.
        return qs
    return qs.select_related("requester", "department").prefetch_related("documents")


def queue_queryset(user, naive=False):
    """Requests waiting for a decision, scoped to the approver's department."""
    qs = Request.objects.filter(status__in=[RequestStatus.SUBMITTED, RequestStatus.UNDER_REVIEW])
    if not roles.is_admin(user):
        qs = qs.filter(department=user.department)
    if naive:
        return qs
    return qs.select_related("requester", "department").prefetch_related("documents")
