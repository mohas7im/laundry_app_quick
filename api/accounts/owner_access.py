"""
Who may sign in with Google as owner, and which account they get.

The list (table `owner_google_emails`)
- Starts from OWNER_GOOGLE_EMAILS in the server settings: copied into the table once, the
  first time the list is needed. After that only the table counts; owners change it on the
  "Owner access" page. Every change is written to the audit log.

The account (one per Google email, for every branch)
- A listed, Google-verified email signs in as the user with that email.
- No such user yet: one is created with the Owner role for all branches and no password
  (it can only sign in with Google).
- A user with that email exists but is not an owner, or is switched off: sign-in is refused.
  Being on the list never gives the Owner role to an existing account.
- Taking an email off the list ends that account's sessions. If the account can only sign in
  with Google, it is also switched off; putting the email back switches it on again.
"""
from django.conf import settings
from django.db import transaction

from roles.models import Permission, Role, RolePermission, UserRole
from roles.seed import ensure_owner_role
from . import audit
from .models import AuditLog, OwnerGoogleEmail, User
from .serializers import is_owner_user
from .tokens import revoke_all_sessions

# why a sign-in was refused; the login page shows a plain message for each
UNVERIFIED = 'unverified'    # Google has not verified this email address
NOT_ALLOWED = 'not_allowed'  # not on the owner list
ACCOUNT = 'account'          # the email belongs to a staff account, or to one that is switched off


class SignInRefused(Exception):
    def __init__(self, code: str):
        super().__init__(code)
        self.code = code


def normalize(email: str) -> str:
    return email.strip().lower()


def ensure_seeded() -> None:
    """First use only: copy OWNER_GOOGLE_EMAILS from the settings into the table."""
    emails = settings.OWNER_GOOGLE_EMAILS
    if not emails or AuditLog.objects.filter(action=audit.OWNER_EMAIL_SEEDED).exists():
        return
    with transaction.atomic():
        for email in emails:
            OwnerGoogleEmail.objects.get_or_create(email=normalize(email))
            audit.record(None, audit.OWNER_EMAIL_SEEDED, target=normalize(email), detail='From the server settings.')


def is_allowed(email: str) -> bool:
    ensure_seeded()
    return OwnerGoogleEmail.objects.filter(email=normalize(email)).exists()


def _google_only_owner(email: str) -> User | None:
    """The owner account for this email if it has no password (Google is its only way in)."""
    user = User.objects.filter(email__iexact=email).first()
    if user is not None and not user.has_usable_password() and is_owner_user(user):
        return user
    return None


@transaction.atomic
def add_email(actor: User, email: str) -> OwnerGoogleEmail:
    """Put an email on the list (the caller has checked it is valid and not there yet)."""
    entry = OwnerGoogleEmail.objects.create(email=normalize(email), added_by=actor)
    detail = ''
    account = _google_only_owner(entry.email)
    if account is not None and not account.is_active:
        account.is_active = True
        account.save(update_fields=['is_active'])
        detail = 'Its owner account was switched on again.'
    audit.record(actor, audit.OWNER_EMAIL_ADDED, target=entry.email, detail=detail)
    return entry


@transaction.atomic
def remove_email(actor: User, entry: OwnerGoogleEmail) -> None:
    """Take an email off the list and end what it could reach (see the module text)."""
    email = entry.email
    entry.delete()
    detail = ''
    user = User.objects.filter(email__iexact=email).first()
    if user is not None:
        account = _google_only_owner(email)
        if account is not None and account.is_active:
            account.is_active = False  # an inactive user's tokens stop working at once
            account.save(update_fields=['is_active'])
            detail = 'Its owner account was switched off.'
        revoke_all_sessions(user)
    audit.record(actor, audit.OWNER_EMAIL_REMOVED, target=email, detail=detail)


def owner_for_sign_in(claims: dict) -> User:
    """
    The owner account for a verified Google ID token's claims; creates it on the first
    sign-in. Raises SignInRefused (and logs it) when this person may not come in.
    """
    email = normalize(str(claims.get('email') or ''))
    if not email or claims.get('email_verified') is not True:
        raise SignInRefused(UNVERIFIED)
    if not is_allowed(email):
        audit.record(None, audit.OWNER_SIGN_IN_REFUSED, target=email, detail='Not on the owner list.')
        raise SignInRefused(NOT_ALLOWED)

    with transaction.atomic():
        user = User.objects.select_for_update().filter(email__iexact=email).first()
        if user is None:
            owner_role = ensure_owner_role(Role, RolePermission, Permission)
            name = str(claims.get('name') or email)[:150]
            user = User.objects.create_user(email=email, password=None, full_name=name)  # None: no password login
            UserRole.objects.create(user=user, role=owner_role, branch=None)
            audit.record(user, audit.OWNER_ACCOUNT_CREATED, target=email, detail='First Google sign-in.')
            return user
    if not user.is_active or not is_owner_user(user):
        audit.record(None, audit.OWNER_SIGN_IN_REFUSED, target=email,
                     detail='The account with this email is not an active owner.')
        raise SignInRefused(ACCOUNT)
    return user
