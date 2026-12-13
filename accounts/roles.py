"""Roles are Django groups. Keeping the names in one place avoids typos.

We intentionally use groups (not a ``role`` char field) so the Admin can grant
extra Django permissions per role without a code change.
"""

REQUESTER = "Requester"
APPROVER = "Approver"
ADMIN = "Admin"

ROLE_NAMES = [REQUESTER, APPROVER, ADMIN]


def user_roles(user):
    """Return the set of role names the user belongs to (superuser -> Admin)."""
    if not user.is_authenticated:
        return set()
    roles = set(user.groups.filter(name__in=ROLE_NAMES).values_list("name", flat=True))
    if user.is_superuser:
        roles.add(ADMIN)
    return roles


def has_role(user, role):
    return role in user_roles(user)


def ensure_groups():
    """Create the three role groups if they do not exist yet. Idempotent."""
    from django.contrib.auth.models import Group

    return {name: Group.objects.get_or_create(name=name)[0] for name in ROLE_NAMES}


def is_admin(user):
    return has_role(user, ADMIN)


def is_approver(user):
    return has_role(user, APPROVER)


def is_requester(user):
    return has_role(user, REQUESTER)
