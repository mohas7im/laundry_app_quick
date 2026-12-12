"""
Six-digit email codes: verifying an owner's email, and resetting a password.

- Only an HMAC of the code is stored (never the code), keyed with the server secret, so a copy
  of the table cannot be turned back into codes. Comparing is constant-time.
- A code lives 10 minutes, works once, and dies after 5 wrong tries.
- Asking for a new code ends the older ones of the same kind for that account.
- At most 5 codes per account, per kind, per hour (the per-IP limit is a throttle in views.py).
"""
import hashlib
import hmac
import secrets
from datetime import timedelta

from django.conf import settings
from django.db import transaction
from django.utils import timezone

from roles.models import OWNER_ROLE, UserRole
from .models import EmailCode, OwnerGoogleEmail, User

CODE_LIFETIME = timedelta(minutes=10)
MAX_ATTEMPTS = 5
MAX_CODES_PER_HOUR = 5


def _hash(user_id, purpose: str, code: str) -> str:
    message = f'{user_id}:{purpose}:{code}'.encode()
    return hmac.new(settings.SECRET_KEY.encode(), message, hashlib.sha256).hexdigest()


def send_limit_reached(user: User, purpose: str) -> bool:
    since = timezone.now() - timedelta(hours=1)
    return EmailCode.objects.filter(user=user, purpose=purpose, created_at__gte=since).count() >= MAX_CODES_PER_HOUR


@transaction.atomic
def issue(user: User, purpose: str, email: str = '') -> str:
    """Make a new code for `user` (older unused ones of this kind stop working). Returns the plain code."""
    EmailCode.objects.filter(user=user, purpose=purpose, used_at__isnull=True).update(used_at=timezone.now())
    code = f'{secrets.randbelow(10**6):06d}'
    EmailCode.objects.create(
        user=user, purpose=purpose, email=email[:254], code_hash=_hash(user.pk, purpose, code),
        expires_at=timezone.now() + CODE_LIFETIME,
    )
    return code


def check(user: User, purpose: str, code: str) -> EmailCode | None:
    """
    The code row if `code` is right, still fresh and not used, and marks it used; else None.
    A wrong guess counts against the newest live code, which dies at MAX_ATTEMPTS.
    """
    code = (code or '').strip()
    with transaction.atomic():
        row = (EmailCode.objects.select_for_update()
               .filter(user=user, purpose=purpose, used_at__isnull=True, expires_at__gt=timezone.now(),
                       attempts__lt=MAX_ATTEMPTS)
               .order_by('-created_at').first())
        if row is None:
            return None
        if code.isdigit() and len(code) == 6 and hmac.compare_digest(row.code_hash, _hash(user.pk, purpose, code)):
            row.used_at = timezone.now()
            row.save(update_fields=['used_at'])
            return row
        row.attempts += 1
        row.save(update_fields=['attempts'])
        return None


def active_owners():
    owners = UserRole.objects.filter(branch__isnull=True, role__name=OWNER_ROLE).values('user')
    return User.objects.filter(is_active=True, pk__in=owners)


def reset_recipients(target: User) -> list[str]:
    """
    Where the reset code for `target` goes: always an owner's inbox, so the boss controls every reset.
    - an owner with a verified email: that address;
    - anyone else: the verified email of every active owner;
    - no owner has verified yet: the first address in OWNER_GOOGLE_EMAILS (server settings).
    """
    if target.verified_email and target.email_verified_at and target.pk in set(active_owners().values_list('pk', flat=True)):
        return [target.verified_email]
    found = sorted({o.verified_email for o in active_owners().exclude(verified_email='') if o.email_verified_at})
    if found:
        return found
    return _bootstrap_address()

def _bootstrap_address() -> list[str]:
    """
    The first address in OWNER_GOOGLE_EMAILS (server settings), used while no owner has a verified email.
    Once the owner list (Owner access page) exists, the address must still be on it: removing it there
    also removes its right to receive reset codes.
    """
    first = [e.strip().lower() for e in settings.OWNER_GOOGLE_EMAILS[:1]]
    if not first:
        return []
    listed = set(OwnerGoogleEmail.objects.values_list('email', flat=True))
    return first if not listed or first[0] in listed else []
