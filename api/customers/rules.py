"""
Customer rules that the menu permissions (customers.view / create / edit / delete) do not cover.

Customer type (owner decision, 11 December 2026): anyone who may add a customer chooses
Individual or Company when adding. After that only the owner or a Supervisor may change it,
because the owner's reports split money owed by it.
"""

# Role names, lower case. The owner always may. A role renamed away from these loses the
# right (it fails closed); give it back by adding the new name here.
TYPE_EDITOR_ROLES = frozenset({'supervisor'})


def can_change_type(request) -> bool:
    """
    May this user change an existing customer's type? Read from the access token, like every
    counter permission: the owner, or a Supervisor role that applies in the active branch.
    """
    claims = getattr(request, 'auth', None)
    if claims is None:
        return False
    if claims.get('is_owner'):
        return True
    return any(str(name).lower() in TYPE_EDITOR_ROLES for name in claims.get('roles') or ())
