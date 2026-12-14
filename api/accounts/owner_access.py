"""
Who may sign in with Google as owner, and which account they get.

The list (table `owner_google_emails`)
- Starts from OWNER_GOOGLE_EMAILS in the server settings: copied into the table once, the
  first time the list is needed, unless an owner has already started the list by hand.
  After that only the table counts; owners change it on the "Owner access" page.
  Every change is written to the audit log.
- Each entry is tied to one Google account. The first successful sign-in with a listed email
  stores that account's Google id (`sub`) on the entry. From then on a different Google
  account showing the same email is refused: an address can pass to someone else, the id
  cannot. Removing the entry and adding it again clears the id (a fresh start, by an owner).
- The first sign-in (the one that stores the id) needs more than `email_verified`: for an address
  from another provider Google's claim can outlive a change of mailbox owner. It is accepted only
  for a Gmail/Googlemail address, or when the token's hosted domain (`hd`) is the address's own
  domain. Anything else is refused and audited. After enrollment the id is what counts.

The account (one per Google email, for every branch)
- A listed, Google-verified email signs in as the linked user, or falls back to the user with that
  email. An owner who verifies a listed email by code links it to their existing account.
- No such user yet: one is created with the Owner role for all branches and no password
  (it can only sign in with Google).
- A user with that email exists but is not an owner, or is switched off: sign-in is refused.
  Being on the list never gives the Owner role to an existing account, and never switches
  an account back on (an owner does that on the Users page).
- An account made here is Google-only (users.google_only): password login is refused for it
  and no password can be set for it (login, Users page, owner reset). Owners that already had a
  password stay as they are (the approved legacy exception).
- Each email the user signed in through is kept in owner_google_email_links, which outlives the
  entry, so removing and adding the email again, also after the user's own email was changed (and
  for every address the same user was listed under), finds the same user (still switched off until
  an owner switches it on) instead of creating a second owner.
- The entry remembers the user who signed in through it. Taking an email off the list ends
  every session of that user at once (tokens.revoke_all_sessions: access and refresh
  tokens), also when the user's email was changed on the Users page in the meantime. If
  that account can only sign in with Google, it is also switched off. Before anyone has
  signed in, the entry stands for the owner account with that email.

Sign-in and removal lock the same list row, so one always finishes before the other starts.
"""
from django.conf import settings
from django.db import IntegrityError, connection, transaction
from django.db.models import Q

from roles.models import Permission, Role, RolePermission, UserRole
from roles.seed import ensure_owner_role
from . import audit
from .models import AuditLog, OwnerEmailLink, OwnerGoogleEmail, User
from .serializers import is_owner_user
from .tokens import revoke_all_sessions

# why a sign-in was refused; the login page shows a plain message for each
UNVERIFIED = 'unverified'        # Google has not verified this email address
NOT_ALLOWED = 'not_allowed'      # not on the owner list
ACCOUNT = 'account'              # the email belongs to a staff account, or to one that is switched off
OTHER_GOOGLE = 'other_google'    # the email is listed, but for another Google account than this one
NOT_AUTHORITATIVE = 'not_authoritative'  # first sign-in with an address Google cannot vouch for

# Addresses Google itself issues and controls: `email_verified` for these is authoritative.
GOOGLE_MAIL_DOMAINS = ('gmail.com', 'googlemail.com')

_SEED_LOCK = 7_106_112  # any fixed number: the PostgreSQL advisory lock taken while the list is first filled


class SignInRefused(Exception):
    def __init__(self, code: str, email: str = ''):
        super().__init__(code)
        self.code = code
        self.email = email


class DuplicateEmail(Exception):
    """The email is already on the list (found by the database, e.g. two adds at the same moment)."""


def normalize(email: str) -> str:
    return email.strip().lower()


def _list_started() -> bool:
    """True once the settings were copied in, or an owner added an email by hand."""
    return AuditLog.objects.filter(action__in=[audit.OWNER_EMAIL_SEEDED, audit.OWNER_EMAIL_ADDED]).exists()


def ensure_seeded() -> None:
    """
    First use only: copy OWNER_GOOGLE_EMAILS from the settings into the table.
    Call it on its own, before the transaction of the request's real work, so that a
    request that fails afterwards does not take the copy back with it.
    """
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


def google_vouches_for(claims: dict, email: str) -> bool:
    """
    True when Google's word that the person owns `email` can be trusted for a first enrollment: the
    address is a Gmail address (Google runs the mailbox), or the token's hosted domain (`hd`, a
    Google Workspace domain) is the address's own domain. For any other provider `email_verified`
    can outlive a change of mailbox owner, so such an address is refused.
    """
    domain = email.rpartition('@')[2]
    if not domain:
        return False
    if domain in GOOGLE_MAIL_DOMAINS:
        return True
    return str(claims.get('hd') or '').strip().lower() == domain


def _user_of(entry: OwnerGoogleEmail) -> User | None:
    """
    The user behind a list entry, locked until the transaction ends: the entry's linked user,
    else the durable email link, else the user whose email it is.
    """
    users = User.objects.select_for_update()
    bound = entry.bound_user_id()
    if bound:
        return users.filter(pk=bound).first()
    return users.filter(email__iexact=entry.email).first()


def _account_of(entry: OwnerGoogleEmail) -> User | None:
    """
    The account this entry lets in, locked until the transaction ends: the user that signed in
    through it (whatever their email is now), or, before any sign-in, the owner with its email.
    A staff account that merely has a listed email could never use Google: not returned.
    """
    user = _user_of(entry)
    return user if user is not None and (entry.bound_user_id() or is_owner_user(user)) else None


def link_verified_email(user: User, email: str) -> bool:
    """Link a code-verified, listed email. Return False if the address is tied to another account.

    Call in the verification transaction after ensure_seeded(). The list row serializes linking
    with Google sign-in and removal.
    """
    email = normalize(email)
    entry = OwnerGoogleEmail.objects.select_for_update().filter(email=email).first()
    if entry is None:
        return True

    account = _user_of(entry)
    link = OwnerEmailLink.objects.filter(email=email).first()
    if (
        (account is not None and account.pk != user.pk)
        or (link is not None and link.user_id != user.pk)
        or (entry.google_sub and account is None)
    ):
        audit.record(user, audit.OWNER_EMAIL_LINK_CONFLICT, target=email,
                     detail='Verified by code, but already tied to a different account.')
        return False

    if entry.user_id != user.pk:
        entry.user = user
        entry.save(update_fields=['user'])
    if link is None:
        OwnerEmailLink.objects.create(email=email, user=user)
        audit.record(user, audit.OWNER_EMAIL_LINKED, target=email, detail='Linked after email verification by code.')
    return True


def add_email(actor: User, email: str) -> OwnerGoogleEmail:
    """Put an email on the list, tied to no Google account yet. Raises DuplicateEmail if it is there."""
    email = normalize(email)
    try:
        with transaction.atomic():
            entry = OwnerGoogleEmail.objects.create(email=email, added_by=actor)
            audit.record(actor, audit.OWNER_EMAIL_ADDED, target=email)
    except IntegrityError:
        raise DuplicateEmail(email) from None
    return entry


@transaction.atomic
def remove_email(actor: User, entry: OwnerGoogleEmail) -> None:
    """Take an email off the list and end what it could reach (see the module text)."""
    locked = OwnerGoogleEmail.objects.select_for_update().filter(pk=entry.pk).first()
    if locked is None:
        return  # someone else removed it a moment ago
    email = locked.email
    account = _account_of(locked)
    locked.delete()
    detail = ''
    if account is not None:
        revoke_all_sessions(account)  # its access and refresh tokens stop working now
        if not account.has_usable_password() and account.is_active:
            account.is_active = False  # no way in is left: switch it off
            account.save(update_fields=['is_active'])
            detail = 'Its owner account was switched off.'
    audit.record(actor, audit.OWNER_EMAIL_REMOVED, target=email, detail=detail)


def revoke_entries_of_deleted_user(actor: User, user: User) -> None:
    """
    Call inside the transaction that deletes `user`. Takes every list entry that lets this user in off
    the list (the entry holds the Google id, so it goes with its id): otherwise the same Google
    account could sign in after the deletion and be given a fresh, active owner account. Putting the
    email back on the list is then a decision an owner takes on the Owner access page.
    """
    # only entries linked to this user, never matched by email text: the address may have passed to
    # another account (an owner changed their email, a staff account took the old one)
    linked_emails = OwnerEmailLink.objects.filter(user=user).values('email')
    entries = OwnerGoogleEmail.objects.select_for_update().filter(
        Q(user=user) | Q(user__isnull=True, email__in=linked_emails))
    for entry in entries:
        email = entry.email
        entry.delete()
        audit.record(actor, audit.OWNER_EMAIL_REMOVED, target=email,
                     detail='Taken off the list: its user was deleted.')


@transaction.atomic
def owner_for_sign_in(claims: dict) -> User:
    """
    The owner account for a verified Google ID token's claims; creates it on the first sign-in.
    Raises SignInRefused when this person may not come in.

    Call ensure_seeded() first, then call this inside the transaction that also issues the
    login tokens: the list row stays locked until that transaction ends, so a removal waits
    and then sees the finished sign-in.
    """
    email = normalize(str(claims.get('email') or ''))
    sub = str(claims.get('sub') or '')
    if not email or not sub or claims.get('email_verified') is not True:
        raise SignInRefused(UNVERIFIED, email)
    entry = OwnerGoogleEmail.objects.select_for_update().filter(email=email).first()
    if entry is None:
        raise SignInRefused(NOT_ALLOWED, email)
    if entry.google_sub and entry.google_sub != sub:
        raise SignInRefused(OTHER_GOOGLE, email)

    if not entry.google_sub and not google_vouches_for(claims, email):  # first enrollment only
        raise SignInRefused(NOT_AUTHORITATIVE, email)

    # the user who signed in through this entry before (their email may have been changed since),
    # otherwise the user tied to this email, otherwise the user with this email
    user = _user_of(entry)
    if user is not None and (not user.is_active or not is_owner_user(user)):
        raise SignInRefused(ACCOUNT, email)

    if user is None:
        owner_role = ensure_owner_role(Role, RolePermission, Permission)
        name = str(claims.get('name') or email)[:150]
        try:
            with transaction.atomic():  # savepoint: a lost race must not poison the outer transaction
                user = User.objects.create_user(  # password None: no password login, ever (google_only)
                    email=email, password=None, full_name=name, google_only=True)
                UserRole.objects.create(user=user, role=owner_role, branch=None)
        except IntegrityError:
            # the Users page made an account with this email a moment ago: take the one that won,
            # locked, and hold it to the same rules as an account that was there before
            user = User.objects.select_for_update().filter(email__iexact=email).first()
            if user is None or not user.is_active or not is_owner_user(user):
                raise SignInRefused(ACCOUNT, email) from None
        else:
            audit.record(user, audit.OWNER_ACCOUNT_CREATED, target=email, detail='First Google sign-in.')
    if not entry.google_sub or entry.user_id != user.pk:
        if not entry.google_sub:  # first successful sign-in: from now on only this Google account
            audit.record(user, audit.OWNER_GOOGLE_ENROLLED, target=email,
                         detail='This Google account is now the only one accepted for this email.')
        entry.google_sub = sub
        entry.user = user  # removal ends this user's sessions, whatever their email is by then
        entry.save(update_fields=['google_sub', 'user'])
    # kept after the entry is removed: adding the email again finds this user (and it never makes a second owner)
    link, created = OwnerEmailLink.objects.get_or_create(email=email, defaults={'user': user})
    if not created and link.user_id != user.pk:
        link.user = user
        link.save(update_fields=['user'])
    return user
