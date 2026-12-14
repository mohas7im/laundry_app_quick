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
OWNER_EMAIL_CODE_SENT = 'owner_email.code_sent'  # an owner asked for the code that verifies their email
OWNER_EMAIL_VERIFIED = 'owner_email.verified'
OWNER_EMAIL_LINKED = 'owner_email.linked'
OWNER_EMAIL_LINK_CONFLICT = 'owner_email.link_conflict'
PASSWORD_RESET_REQUESTED = 'password_reset.requested'  # target = the account; the code went to the owner
PASSWORD_RESET_DONE = 'password_reset.done'            # the account's password was reset with that code
USER_UPDATED = 'user.updated'                    # a field of a user changed on the Users page (names only, no values of secrets)
USER_PASSWORD_SET = 'user.password_set'          # by someone else (the owner, or the Users form); never the password


def record(actor: User | None, action: str, target: str = '', detail: str = '') -> AuditLog:
    """Add a row. `actor` None = the system itself (e.g. the first-use copy from the settings)."""
    return AuditLog.objects.create(
        actor=actor,
        actor_email=actor.audit_name if actor is not None else '',
        action=action,
        target=target[:254],
        detail=detail[:255],
    )
