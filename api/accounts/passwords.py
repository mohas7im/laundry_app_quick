"""
The owner sets or resets another user's password ("Users & passwords" page).

- Only the owner may do it (the view checks the Owner role in the database).
- The new password goes through Django's password validators and is stored hashed.
  It is never returned, shown again or written to a log.
- Afterwards every session of that user ends: their refresh tokens are blacklisted, so no
  device can get a new access token. An access token already handed out stops within its
  15-minute life (the same as after a password change or a deactivation today).
- An owner account that signs in with Google only gets no password here: that would open
  a second way in to an account the owner chose to protect with Google.
- Every set is one audit row: who did it, for whom, when. Never the password.
"""
from django.db import transaction

from . import audit
from .models import User
from .serializers import is_owner_user
from .tokens import revoke_all_sessions

GOOGLE_ONLY_MESSAGE = 'This owner signs in with Google and has no password.'


def is_google_only_owner(user: User) -> bool:
    return not user.has_usable_password() and is_owner_user(user)


@transaction.atomic
def set_password_by_owner(actor: User, target: User, new_password: str) -> None:
    """Store the (already validated) password for `target`, end their sessions, log who did it."""
    target.set_password(new_password)
    target.save(update_fields=['password'])
    revoke_all_sessions(target)
    audit.record(actor, audit.USER_PASSWORD_SET, target=target.email, detail='Set by the owner. Sessions ended.')
