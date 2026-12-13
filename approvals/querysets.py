"""QuerySet builders for the list views."""

from accounts import roles

from .models import Request, RequestStatus


def my_requests_queryset(user):
    return Request.objects.filter(requester=user)


def queue_queryset(user):
    """Requests waiting for a decision, scoped to the approver's department."""
    qs = Request.objects.filter(status__in=[RequestStatus.SUBMITTED, RequestStatus.UNDER_REVIEW])
    if not roles.is_admin(user):
        qs = qs.filter(department=user.department)
    return qs
