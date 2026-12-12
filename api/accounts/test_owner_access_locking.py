"""
The owner list at the same moment from two database connections: a Google sign-in against
a removal of that email, and two first uses of the list.

Whichever comes first, nobody is left with owner access after their email was removed.
"""
import threading
import time

from django.db import connection, transaction
from django.test import TransactionTestCase, override_settings
from rest_framework_simplejwt.exceptions import TokenError
from rest_framework_simplejwt.tokens import RefreshToken

from roles.models import Permission, Role, RolePermission, UserRole
from roles.seed import ensure_owner_role
from . import audit, owner_access
from .models import AuditLog, OwnerGoogleEmail, User
from .serializers import StaffUserSerializer
from .tokens import build_tokens, revoke_all_sessions

BOSS = 'boss@example.com'  # made-up addresses only
CLAIMS = {'sub': '1234567890', 'email': BOSS, 'email_verified': True, 'name': 'The Boss', 'hd': 'example.com'}


class OwnerListLockTests(TransactionTestCase):
    serialized_rollback = True  # keep what the migrations created for the tests that run after this one

    def setUp(self):
        self.owner = User.objects.create_user(email='owner@shop.com', password='Str0ng-pass-123', full_name='Owner')
        UserRole.objects.create(user=self.owner, role=ensure_owner_role(Role, RolePermission, Permission))

    def together(self, *jobs):
        """Runs each job in its own thread (so its own database connection); returns their results in order."""
        results, errors = [None] * len(jobs), []

        def run(index, job):
            try:
                results[index] = job()
            except Exception as error:  # the assert below shows it
                errors.append(repr(error))
            finally:
                connection.close()

        threads = [threading.Thread(target=run, args=(index, job)) for index, job in enumerate(jobs)]
        for thread in threads:
            thread.start()
        for thread in threads:
            thread.join(timeout=30)
        self.assertEqual(errors, [])
        return results

    def sign_in(self, *, before=lambda: None, inside=lambda: None):
        """What the Google callback does: one transaction for the account and its tokens."""
        def job():
            before()
            try:
                with transaction.atomic():
                    user = owner_access.owner_for_sign_in(CLAIMS)
                    refresh = build_tokens(user)[0]
                    inside()
            except owner_access.SignInRefused as refused:
                return refused.code
            return str(refresh)
        return job

    def remove(self, *, before=lambda: None, inside=lambda: None):
        def job():
            before()
            with transaction.atomic():
                owner_access.remove_email(self.owner, OwnerGoogleEmail.objects.get(email=BOSS))
                inside()
        return job

    def test_removal_during_a_first_sign_in_waits_then_ends_that_session(self):
        OwnerGoogleEmail.objects.create(email=BOSS)
        holding = threading.Event()

        def hold():  # the sign-in has the list row locked; the removal starts now and has to wait
            holding.set()
            time.sleep(1)

        refresh, _ = self.together(self.sign_in(inside=hold), self.remove(before=lambda: holding.wait(10)))

        self.assertFalse(OwnerGoogleEmail.objects.filter(email=BOSS).exists())
        self.assertFalse(User.objects.get(email=BOSS).is_active)  # the removal saw the new account
        with self.assertRaises(TokenError):                       # ... and its session
            RefreshToken(refresh)

    def test_sign_in_during_a_removal_waits_then_is_refused(self):
        OwnerGoogleEmail.objects.create(email=BOSS)
        holding = threading.Event()

        def hold():  # the removal has the list row locked; the sign-in starts now and has to wait
            holding.set()
            time.sleep(1)

        _, answer = self.together(self.remove(inside=hold), self.sign_in(before=lambda: holding.wait(10)))

        self.assertEqual(answer, owner_access.NOT_ALLOWED)
        self.assertFalse(User.objects.filter(email=BOSS).exists())  # no owner account was made

    def test_user_edit_in_flight_while_sessions_are_ended_does_not_undo_it(self):
        loaded, revoked = threading.Event(), threading.Event()

        def edit():  # the Users form: load the user, (sessions are ended meanwhile), save the change
            with transaction.atomic():
                user = User.objects.get(pk=self.owner.pk)
                loaded.set()
                revoked.wait(10)
                StaffUserSerializer().update(user, {'phone': '050 000 0000'})

        def revoke():
            loaded.wait(10)
            revoke_all_sessions(User.objects.get(pk=self.owner.pk))
            revoked.set()

        self.together(edit, revoke)
        saved = User.objects.get(pk=self.owner.pk)
        self.assertEqual((saved.phone, saved.token_version), ('050 000 0000', 1))

    def test_two_adds_of_one_email_at_the_same_moment_give_one_entry_and_one_duplicate(self):
        start = threading.Barrier(2, timeout=10)

        def add():
            start.wait()
            try:
                return owner_access.add_email(self.owner, 'Salman@Example.com').email
            except owner_access.DuplicateEmail:
                return 'duplicate'

        self.assertEqual(sorted(self.together(add, add)), ['duplicate', 'salman@example.com'])
        self.assertEqual(OwnerGoogleEmail.objects.filter(email='salman@example.com').count(), 1)
        self.assertEqual(AuditLog.objects.filter(action=audit.OWNER_EMAIL_ADDED).count(), 1)

    @override_settings(OWNER_GOOGLE_EMAILS=[BOSS])
    def test_two_first_uses_copy_the_settings_once(self):
        start = threading.Barrier(2, timeout=10)

        def first_use():
            start.wait()
            owner_access.ensure_seeded()

        self.together(first_use, first_use)
        self.assertEqual(list(OwnerGoogleEmail.objects.values_list('email', flat=True)), [BOSS])
        self.assertEqual(AuditLog.objects.filter(action=audit.OWNER_EMAIL_SEEDED).count(), 1)

        # removed afterwards: a late first-use call does not bring it back
        owner_access.remove_email(self.owner, OwnerGoogleEmail.objects.get(email=BOSS))
        self.together(first_use, first_use)
        self.assertFalse(OwnerGoogleEmail.objects.exists())
