"""
Who may sign in with Google as owner, and which account they get.

The list (table `owner_google_emails`)
- Starts from OWNER_GOOGLE_EMAILS in the server settings: copied into the table once, the
  first time the list is needed, unless an owner has already started the list by hand.
  After that only the table counts; owners change it on the "Owner access" page.
  Every change is written to the audit log.

The account (one per Google email, for every branch)
- A listed, Google-verified email signs in as the user with that email.
- No such user yet: one is created with the Owner role for all branches and no password
  (it can only sign in with Google).
- A user with that email exists but is not an owner, or is switched off: sign-in is refused.
  Being on the list never gives the Owner role to an existing account, and never switches
  an account back on (an owner does that on the Users page).
- Taking an email off the list ends the sessions of the owner account with that email. If
  that account can only sign in with Google, it is also switched off, which stops the
  access token it already holds at once.

Sign-in and removal lock the same list row, so one always finishes before the other starts.
"""
from django.conf import settings
from django.db import connection, transaction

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

_SEED_LOCK = 7_106_112  # any fixed number: the PostgreSQL advisory lock taken while the list is first filled


class SignInRefused(Exception):
    def __init__(self, code: str, email: str = ''):
        super().__init__(code)
        self.code = code
        self.email = email


def normalize(email: str) -> str:
    return email.strip().lower()


def _list_started() -> bool:
    """True once the settings were copied in, or an owner added an email by hand."""
    return AuditLog.objects.filter(action__in=[audit.OWNER_EMAIL_SEEDED, audit.OWNER_EMAIL_ADDED]).exists()


def ensure_seeded() -> None:
    """First use only: copy OWNER_GOOGLE_EMAILS from the settings into the table."""
    emails = settings.OWNER_GOOGLE_EMAILS
    if not emails or _list_started():
        return
    with transaction.atomic():
        with connection.cursor() as cursor:
            # one request at a time from here; the lock ends with the transaction
            cursor.execute('SELECT pg_advisory_xact_lock(%s)', [_SEED_LOCK])
        if _list_started():  # another request did it while this one waited
            return
        for email in emails:
            OwnerGoogleEmail.objects.get_or_create(email=normalize(email))
            audit.record(None, audit.OWNER_EMAIL_SEEDED, target=normalize(email), detail='From the server settings.')


def _owner_account(email: str) -> User | None:
    """The user with this email, if it holds the Owner role (locked until the transaction ends)."""
    user = User.objects.select_for_update().filter(email__iexact=email).first()
    return user if user is not None and is_owner_user(user) else None


@transaction.atomic
def add_email(actor: User, email: str) -> OwnerGoogleEmail:
    """Put an email on the list (the caller has checked it is valid and not there yet)."""
    entry = OwnerGoogleEmail.objects.create(email=normalize(email), added_by=actor)
    audit.record(actor, audit.OWNER_EMAIL_ADDED, target=entry.email)
    return entry


@transaction.atomic
def remove_email(actor: User, entry: OwnerGoogleEmail) -> None:
    """Take an email off the list and end what it could reach (see the module text)."""
    locked = OwnerGoogleEmail.objects.select_for_update().filter(pk=entry.pk).first()
    if locked is None:
        return  # someone else removed it a moment ago
    email = locked.email
    locked.delete()
    detail = ''
    account = _owner_account(email)  # a staff account with this email could never use Google: left alone
    if account is not None:
        revoke_all_sessions(account)
        if not account.has_usable_password() and account.is_active:
            account.is_active = False  # an inactive user's tokens stop working at once
            account.save(update_fields=['is_active'])
            detail = 'Its owner account was switched off.'
    audit.record(actor, audit.OWNER_EMAIL_REMOVED, target=email, detail=detail)


@transaction.atomic
def owner_for_sign_in(claims: dict) -> User:
    """
    The owner account for a verified Google ID token's claims; creates it on the first sign-in.
    Raises SignInRefused when this person may not come in.

    Call it inside the transaction that also issues the login tokens: the list row stays
    locked until that transaction ends, so a removal waits and then sees the finished sign-in.
    """
    email = normalize(str(claims.get('email') or ''))
    if not email or claims.get('email_verified') is not True:
        raise SignInRefused(UNVERIFIED, email)
    ensure_seeded()
    if OwnerGoogleEmail.objects.select_for_update().filter(email=email).first() is None:
        raise SignInRefused(NOT_ALLOWED, email)

    user = User.objects.select_for_update().filter(email__iexact=email).first()
    if user is None:
        owner_role = ensure_owner_role(Role, RolePermission, Permission)
        name = str(claims.get('name') or email)[:150]
        user = User.objects.create_user(email=email, password=None, full_name=name)  # None: no password login
        UserRole.objects.create(user=user, role=owner_role, branch=None)
        audit.record(user, audit.OWNER_ACCOUNT_CREATED, target=email, detail='First Google sign-in.')
    elif not user.is_active or not is_owner_user(user):
        raise SignInRefused(ACCOUNT, email)
    return user
