from accounts import roles as role_utils


def role_context(request):
    """Expose role checks to templates so nav/controls match the permission matrix."""
    user = getattr(request, "user", None)
    return {
        "is_requester": role_utils.is_requester(user) if user else False,
        "is_approver": role_utils.is_approver(user) if user else False,
        "is_admin": role_utils.is_admin(user) if user else False,
    }
