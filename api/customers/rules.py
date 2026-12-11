"""
Customer rules that the menu permissions (customers.view / create / edit / delete) do not cover.

Customer type (owner decision, 11 December 2026): anyone who may add a customer chooses
Individual or Company when adding. After that only the owner or a Supervisor may change it,
because the owner's reports split money owed by it.
"""
from accounts.access import get_access

# Role names, lower case (the match ignores letter case). The owner always may. A role
# renamed away from these loses the right (it fails closed); give it back by adding the
# new name here.
TYPE_EDITOR_ROLES = frozenset({'supervisor'})


def can_change_type(request) -> bool:
    """
    May this user change an existing customer's type? The owner, or a Supervisor role that
    applies in the branch they are working in (given for that branch, or for the whole business).

    The roles are read from the DATABASE on every call, not from the access token: someone
    whose role was just taken away loses this at once, not when their token runs out.
    The token only says which branch they are working in.
    """
    user = getattr(request, 'user', None)
    if user is None or not user.is_authenticated:
        return False
    if not hasattr(request, '_access'):
        request._access = get_access(user)
    access = request._access
    if access.is_owner:
        return True
    claims = getattr(request, 'auth', None)
    here = access.branch(claims.get('active_branch_id')) if claims is not None else None
    roles = here.roles if here is not None else access.org_roles
    return any(role.name.lower() in TYPE_EDITOR_ROLES for role in roles)
