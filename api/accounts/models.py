import uuid

from django.contrib.auth.base_user import AbstractBaseUser, BaseUserManager
from django.db import models
from django.db.models.functions import Lower
from django.utils import timezone


class UserManager(BaseUserManager):
    use_in_migrations = True

    def create_user(self, email, password=None, **extra_fields):
        if not email:
            raise ValueError('Email is required')
        email = self.normalize_email(email).lower()
        user = self.model(email=email, **extra_fields)
        user.set_password(password)
        user.save(using=self._db)
        return user


class User(AbstractBaseUser):
    """
    A login account (table `users`). What a user may do comes from their roles
    (`user_roles`), never from flags on this table.
    """

    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    full_name = models.CharField(max_length=150, db_column='name')
    email = models.EmailField(max_length=254, unique=True)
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
    # The owner-list email this user signs in through (lower case). It stays when the user's own
    # email is changed or the list entry is removed, so adding the email again finds the same user.
    google_email = models.CharField(max_length=254, blank=True, default='', db_default='')
    date_joined = models.DateTimeField(default=timezone.now, db_column='created_at')

    objects = UserManager()

    USERNAME_FIELD = 'email'
    EMAIL_FIELD = 'email'
    REQUIRED_FIELDS = ['full_name']

    class Meta:
        db_table = 'users'
        ordering = ['full_name']
        constraints = [
            models.UniqueConstraint(Lower('email'), name='users_email_lower_uq'),
        ]

    def __str__(self):
        return f'{self.full_name} <{self.email}>'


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

    def is_for(self, user) -> bool:
        """True if `user` signs in through this entry (or, before any sign-in, has its email)."""
        return (self.user_id == user.pk or self.email == user.email.strip().lower()
                or self.email == user.google_email)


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
