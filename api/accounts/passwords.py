"""
The owner sets or resets another user's password ("Users & passwords" page).

- Only the owner may do it (the view checks the Owner role in the database).
- The new password goes through Django's password validators and is stored hashed.
  It is never returned, shown again or written to a log.
- Afterwards every session of that user ends at once (tokens.revoke_all_sessions): their
  token version is raised, so the access and refresh tokens they hold are refused from the
  next request on, and their refresh tokens are blacklisted.
- An owner account that signs in with Google only gets no password here: that would open
  a second way in to an account the owner chose to protect with Google.
- Every set is one audit row: who did it, for whom, when. Never the password.
"""
from django.db import transaction

from . import audit
from .models import User
from .tokens import revoke_all_sessions

GOOGLE_ONLY_MESSAGE = 'This owner signs in with Google and has no password.'


def is_google_only_owner(user: User) -> bool:
    """The one Google-only flag (users.google_only, set when the first Google sign-in made the account)."""
    return user.google_only


@transaction.atomic
def set_password_by_owner(actor: User, target: User, new_password: str) -> None:
    """Store the (already validated) password for `target`, end their sessions, log who did it."""
    target.set_password(new_password)
    target.save(update_fields=['password'])
    revoke_all_sessions(target)
    audit.record(actor, audit.USER_PASSWORD_SET, target=target.audit_name, detail='Set by the owner. Sessions ended.')
