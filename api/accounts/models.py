import re
import uuid

from django.contrib.auth.base_user import AbstractBaseUser, BaseUserManager
from django.db import models, transaction
from django.db.models.functions import Lower
from django.utils import timezone


USERNAME_RE = re.compile(r'^[a-z0-9][a-z0-9._-]{0,38}[a-z0-9]$|^[a-z0-9]$')


def clean_username(value: str | None) -> str:
    """Lower case, trimmed. Not checked: see USERNAME_RE and the serializers."""
    return (value or '').strip().lower()


def username_from_email(email: str | None) -> str:
    """The part of an email before the @ ("comfort" for comfort@comfort.ae), or '' if it is not a valid username."""
    local = clean_username((email or '').split('@')[0])
    return local if USERNAME_RE.match(local) else ''


class UserManager(BaseUserManager):
    use_in_migrations = True

    def create_user(self, email=None, password=None, *, username=None, **extra_fields):
        """
        An account needs a username or an email. The email is optional for staff (usernames are the
        main login); with an email and no username, the username is the part before the @ if it is free.
        """
        email = self.normalize_email((email or '').strip()).lower() or None
        username = clean_username(username) or None
        if not username:
            candidate = username_from_email(email)
            if candidate and not self.filter(username__iexact=candidate).exists():
                username = candidate
        if not email and not username:
            raise ValueError('A username or an email is required')
        user = self.model(email=email, username=username, **extra_fields)
        user.set_password(password)
        user.save(using=self._db)
        return user

    def get_by_natural_key(self, username):
        return self.get(username__iexact=clean_username(username))

    async def aget_by_natural_key(self, username):
        return await self.aget(username__iexact=clean_username(username))

    def create_superuser(self, username=None, password=None, **extra_fields):
        """Create a password account with the application's organization-wide Owner role."""
        from roles.models import Permission, Role, RolePermission, UserRole
        from roles.seed import ensure_owner_role

        with transaction.atomic():
            user = self.create_user(username=username, password=password, **extra_fields)
            owner_role = ensure_owner_role(Role, RolePermission, Permission)
            UserRole.objects.create(user=user, role=owner_role, branch=None)
        return user


class User(AbstractBaseUser):
    """
    A login account (table `users`). What a user may do comes from their roles
    (`user_roles`), never from flags on this table.
    """

    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    full_name = models.CharField(max_length=150, db_column='name')
    # Accounts without a username can still use their email.
    username = models.CharField(max_length=40, blank=True, null=True, unique=True)
    # Optional for staff. Unique ignoring case when set (users_email_lower_uq).
    email = models.EmailField(max_length=254, blank=True, null=True, unique=True)
    password = models.CharField(max_length=255, db_column='password_hash')
    phone = models.CharField(max_length=30, blank=True)
    is_active = models.BooleanField(default=True)
    # approval PIN (a manager types it to approve a big discount or a change to a paid order);
    # an HMAC of the PIN, see accounts/pins.py
    pin_hash = models.CharField(max_length=64, blank=True)
    # Every login token carries this number ("tv") and is refused once it no longer matches:
    # raising it ends all of the user's sessions at once (accounts/tokens.py: revoke_all_sessions).
    token_version = models.PositiveIntegerField(default=0, db_default=0)
    # True for an owner account that the first Google sign-in created: Google is its only way in.
    # Password login is refused for it and no password can be set for it (login, Users page, owner
    # reset). Owners that already had a password before Google sign-in stay False (legacy exception).
    google_only = models.BooleanField(default=False, db_default=False)
    # Owner profile: an address whose owner proved they read it (a 6-digit code, accounts/codes.py).
    # An owner without it has an incomplete profile: owner-only pages stay closed (accounts/access.py).
    # Password-reset codes also go to the owners' verified addresses.
    verified_email = models.EmailField(max_length=254, blank=True, default='', db_default='')
    email_verified_at = models.DateTimeField(null=True, blank=True)
    date_joined = models.DateTimeField(default=timezone.now, db_column='created_at')

    objects = UserManager()

    USERNAME_FIELD = 'username'
    EMAIL_FIELD = 'email'
    REQUIRED_FIELDS = ['full_name']  # email is optional for createsuperuser

    class Meta:
        db_table = 'users'
        ordering = ['full_name']
        constraints = [
            models.UniqueConstraint(Lower('email'), condition=~models.Q(email=''), name='users_email_lower_uq'),
            models.UniqueConstraint(Lower('username'), condition=~models.Q(username=''), name='users_username_lower_uq'),
        ]

    def __str__(self):
        return f'{self.full_name} <{self.email or self.username}>'

    def save(self, *args, **kwargs):
        for field in ('email', 'username'):
            if self.__dict__.get(field) == '':
                setattr(self, field, None)
        super().save(*args, **kwargs)

    @property
    def audit_name(self):
        """Who an audit row names: the email if there is one, else the username."""
        return self.email or self.username or ''


class OwnerGoogleEmail(models.Model):
    """
    A Google account that may sign in as owner (table `owner_google_emails`).
    The rules are in accounts/owner_access.py. Emails are stored in lower case.
    """

    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    email = models.EmailField(max_length=254, unique=True)
    # Google's own id ("sub") of the account that first signed in with this email. From then on
    # only that Google account gets in: an email address can pass to someone else, the id cannot.
    # '' = nobody has signed in with it yet. Removing the entry and adding it again clears it.
    google_sub = models.CharField(max_length=255, blank=True)
    # The owner account that signs in through this entry, set at that first sign-in. The entry
    # follows this user, not the email text: the user's email can be changed later on the Users page.
    user = models.ForeignKey(User, null=True, blank=True, on_delete=models.SET_NULL, related_name='+')
    # empty = put there by the server settings (OWNER_GOOGLE_EMAILS), not by a person
    added_by = models.ForeignKey(User, null=True, blank=True, on_delete=models.SET_NULL, related_name='+')
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        db_table = 'owner_google_emails'
        ordering = ['email']
        verbose_name = 'owner sign-in email'
        verbose_name_plural = 'owner sign-in emails'
        constraints = [
            models.UniqueConstraint(Lower('email'), name='owner_google_emails_email_lower_uq'),
        ]

    def __str__(self):
        return self.email

    def bound_user_id(self):
        """The user this email stands for once someone signed in through it, else None: the entry's own user,
        else the link kept from an earlier entry for the same email (removed and added again)."""
        if self.user_id:
            return self.user_id
        return OwnerEmailLink.objects.filter(email=self.email).values_list('user_id', flat=True).first()

    def is_for(self, user) -> bool:
        """True if `user` signs in through this entry (or, before any sign-in, has its email)."""
        bound = self.bound_user_id()
        return bound == user.pk if bound else self.email == (user.email or '').strip().lower()

    def account_is_off(self) -> bool:
        """True if the user this email lets in is switched off (found the way sign-in finds it)."""
        bound = self.bound_user_id()
        users = User.objects.filter(pk=bound) if bound else User.objects.filter(email__iexact=self.email)
        return users.filter(is_active=False).exists()


class OwnerEmailLink(models.Model):
    """
    Which user an owner-list email belongs to, kept for good (table `owner_google_email_links`).
    Written at the first sign-in through an email and never removed with the list entry, so removing
    an email and adding it again, also after the user's own email was changed, finds the same user
    (still switched off until an owner switches it on) instead of creating a second owner.
    One row per email; a user can have several (an owner whose email was changed and listed again).
    """

    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    email = models.EmailField(max_length=254, unique=True)  # lower case
    user = models.ForeignKey(User, on_delete=models.CASCADE, related_name='+')

    class Meta:
        db_table = 'owner_google_email_links'


def has_listed_entry(user) -> bool:
    """
    True if an owner-list entry is linked to this user: the entry they signed in through, or, for an
    entry that was removed and added again (no user on it yet), the email the user is linked to.
    Never decided by email text alone.
    """
    return OwnerGoogleEmail.objects.filter(
        models.Q(user=user)
        | models.Q(user__isnull=True, email__in=OwnerEmailLink.objects.filter(user=user).values('email'))
    ).exists()


def can_sign_in(user) -> bool:
    """
    True if an active account still has a way in: a password (a legacy owner, who is not google_only), or, for a
    Google-only owner, a linked entry on the owner list.
    """
    if not user.is_active:
        return False
    if user.google_only:
        return has_listed_entry(user)
    return user.has_usable_password() or has_listed_entry(user)


class EmailCode(models.Model):
    """
    A 6-digit code sent by email (table `email_codes`): verify an owner's email, or reset a password.
    Only a hash of the code is stored (accounts/codes.py). A code works once, for 10 minutes, and dies
    after 5 wrong tries. Never holds the code itself.
    """

    VERIFY_EMAIL = 'verify_email'
    RESET_PASSWORD = 'reset_password'

    user = models.ForeignKey(User, on_delete=models.CASCADE, related_name='+')
    purpose = models.CharField(max_length=20)
    code_hash = models.CharField(max_length=64)
    # verify_email: the address being verified. reset_password: where the code was sent (display only)
    email = models.CharField(max_length=254, blank=True)
    attempts = models.PositiveSmallIntegerField(default=0)
    expires_at = models.DateTimeField()
    used_at = models.DateTimeField(null=True, blank=True)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        db_table = 'email_codes'
        indexes = [models.Index(fields=['user', 'purpose', '-created_at'], name='email_codes_user_purpose_ix')]


class AuditLog(models.Model):
    """
    Who did what, and when, for account and access actions (table `audit_log`).
    Rows are only added (accounts/audit.py), never changed. Never holds a password.
    """

    actor = models.ForeignKey(User, null=True, blank=True, on_delete=models.SET_NULL, related_name='+')
    # kept as text too, so the row still says who it was after the account is deleted; '' = the system
    actor_email = models.CharField(max_length=254, blank=True)
    action = models.CharField(max_length=50)
    target = models.CharField(max_length=254, blank=True)  # who or what it was done to, e.g. an email
    detail = models.CharField(max_length=255, blank=True)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        db_table = 'audit_log'
        ordering = ['-created_at', '-id']

    def __str__(self):
        return f'{self.created_at:%Y-%m-%d %H:%M} {self.actor_email or "system"}: {self.action} {self.target}'
