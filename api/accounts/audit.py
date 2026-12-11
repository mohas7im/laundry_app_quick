"""
The audit log: one row per account or access action (who, when, what).

    audit.record(request.user, audit.OWNER_EMAIL_ADDED, target='person@example.com')

Never pass a password, PIN or token in `target` or `detail`.
"""
from .models import AuditLog, User

OWNER_EMAIL_SEEDED = 'owner_email.seeded'        # copied from the server settings on first use
OWNER_EMAIL_ADDED = 'owner_email.added'
OWNER_EMAIL_REMOVED = 'owner_email.removed'
OWNER_GOOGLE_ENROLLED = 'owner_google.enrolled'  # the entry is now tied to one Google account (its `sub`)
OWNER_ACCOUNT_CREATED = 'owner_google.account_created'
OWNER_SIGNED_IN = 'owner_google.signed_in'
OWNER_SIGN_IN_REFUSED = 'owner_google.refused'
USER_PASSWORD_SET = 'user.password_set'          # by someone else (the owner, or the Users form); never the password


def record(actor: User | None, action: str, target: str = '', detail: str = '') -> AuditLog:
    """Add a row. `actor` None = the system itself (e.g. the first-use copy from the settings)."""
    return AuditLog.objects.create(
        actor=actor,
        actor_email=actor.email if actor is not None else '',
        action=action,
        target=target[:254],
        detail=detail[:255],
    )
