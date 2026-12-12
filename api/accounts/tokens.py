"""
JWT issuing. The access token carries the user's access for ONE active branch:

    {
      "sub": "<user uuid>",
      "tv": 3,
      "is_owner": false,
      "active_branch_id": "<branch uuid>",
      "roles": ["Cashier"],
      "permissions": ["orders.create", "orders.view"],
      "exp": ..., "iat": ..., "jti": ..., "token_type": "access"
    }

Claims are computed from the RBAC tables whenever tokens are issued: login,
refresh (every 15 min), branch switch and password change. So a role/permission
change reaches the user within one access-token lifetime.

"tv" is the user's token version when the token was made. Every request compares it with
the user's current one (accounts/authentication.py), so revoke_all_sessions ends access
tokens at once, not only at their 15-minute expiry.
"""
from django.conf import settings
from django.db.models import F
from rest_framework_simplejwt.token_blacklist.models import BlacklistedToken, OutstandingToken
from rest_framework_simplejwt.tokens import RefreshToken

from .access import get_access
from .models import User

TOKEN_VERSION_CLAIM = 'tv'


REMEMBER_CLAIM = 'remember'


def remember_of(token, default=True) -> bool:
    """"Stay signed in" of the session this token belongs to (kept through every refresh and branch switch).
    A token made before the claim existed was a persistent one."""
    return bool(token.get(REMEMBER_CLAIM, default)) if token is not None else default


def build_tokens(user, branch_id=None, remember=True):
    """
    Issue a refresh/access pair for `user`, scoped to `branch_id` if the user can
    access it, otherwise to their first accessible branch (or none).
    `remember`: "Stay signed in" ticked = the refresh token lives REFRESH_TOKEN_LIFETIME (30 days);
    not ticked = AUTH_SESSION['SHORT_REFRESH_LIFETIME'] (12 hours), and cookies.py makes it a session cookie.
    Returns (refresh, access, access_info, active BranchAccess or None).
    """
    access = get_access(user)
    active = (access.branch(branch_id) if branch_id else None) or (access.branches[0] if access.branches else None)

    refresh = RefreshToken.for_user(user)
    if not remember:
        refresh.set_exp(lifetime=settings.AUTH_SESSION['SHORT_REFRESH_LIFETIME'])
    refresh[REMEMBER_CLAIM] = bool(remember)
    refresh[TOKEN_VERSION_CLAIM] = user.token_version
    refresh['is_owner'] = access.is_owner
    refresh['active_branch_id'] = str(active.branch.id) if active else None
    if active:
        refresh['roles'] = sorted({role.name for role in active.roles})
        refresh['permissions'] = sorted(active.permissions)
    else:
        refresh['roles'] = sorted({role.name for role in access.org_roles})
        refresh['permissions'] = sorted(access.org_permissions)

    # Claims on the refresh token are copied to the access token.
    return refresh, refresh.access_token, access, active


def token_is_current(token, user) -> bool:
    """False for a token made before the user's sessions were last ended. A token without the claim
    (issued before this check existed) counts as version 0."""
    return token.get(TOKEN_VERSION_CLAIM, 0) == user.token_version


def revoke_all_sessions(user):
    """
    Log `user` out everywhere, now: raise their token version (every access and refresh token
    already handed out is refused from the next request on) and blacklist their refresh tokens.
    `user` is updated in place, so tokens built for it afterwards are valid.
    """
    User.objects.filter(pk=user.pk).update(token_version=F('token_version') + 1)
    user.refresh_from_db(fields=['token_version'])
    for token in OutstandingToken.objects.filter(user=user).exclude(blacklistedtoken__isnull=False):
        BlacklistedToken.objects.get_or_create(token=token)
