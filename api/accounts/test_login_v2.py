"""
Username login, "Stay signed in", owner email verification, forgot password (codes go to the owner),
the owner editing users, and the guarantee that the previous web app's login still works unchanged.
"""
import importlib
from datetime import timedelta
from io import StringIO
from unittest.mock import patch

from django.core import mail
from django.core.cache import cache
from django.core.management import call_command
from django.db import IntegrityError, connection, transaction
from django.db.migrations.executor import MigrationExecutor
from django.test import TransactionTestCase, override_settings
from django.utils import timezone
from rest_framework.test import APIClient
from rest_framework_simplejwt.tokens import RefreshToken

from . import audit, codes, owner_access
from .models import AuditLog, EmailCode, OwnerEmailLink, OwnerGoogleEmail, User
from .test_management import PASSWORD, Base
from .tests import ACCESS, REFRESH, body

NEW_PASSWORD = 'Fresh-start-2468'
OWNER_INBOX = 'boss@gmail.com'


def login(client, **payload):
    payload.setdefault('password', PASSWORD)
    return client.post('/api/auth/login/', payload, format='json')


def code_from_outbox(index=-1):
    """The 6 digits in the newest email."""
    text = mail.outbox[index].body
    return next(word for word in text.replace('\n', ' ').split() if len(word) == 6 and word.isdigit())


class LegacyLoginTests(Base):
    """The previous web app posts {email, password}: nothing about it may change."""

    def setUp(self):
        super().setUp()
        self.staff = self.make_user(email='cashier@example.com', roles=[(self.cashier, self.dxb)])

    def test_legacy_payload_and_response_are_unchanged(self):
        client = APIClient(enforce_csrf_checks=True)
        res = client.post('/api/auth/login/', {'email': 'Cashier@Example.com', 'password': PASSWORD}, format='json')
        self.assertEqual(res.status_code, 200)
        self.assertEqual(set(res.data), {'success', 'message', 'data', 'errors', 'referenced_tables'})
        self.assertTrue(res.data['success'])
        self.assertEqual(res.data['message'], 'Logged in successfully.')
        self.assertEqual(res.data['errors'], [])
        data = body(res)
        # every field the previous app reads is still there, with the same meaning
        for key in ('id', 'email', 'full_name', 'phone', 'is_owner', 'roles', 'permissions',
                    'active_branch_id', 'branches', 'date_joined', 'last_login'):
            self.assertIn(key, data)
        self.assertEqual(data['email'], 'cashier@example.com')
        self.assertFalse(data['is_owner'])
        self.assertNotIn('access', data)
        self.assertNotIn('refresh', data)
        # cookies as before: HttpOnly, persistent (no flag sent), refresh path unchanged
        self.assertTrue(res.cookies[ACCESS]['httponly'])
        self.assertEqual(int(res.cookies[ACCESS]['max-age']), 15 * 60)
        self.assertTrue(res.cookies[REFRESH]['httponly'])
        self.assertTrue(res.cookies[REFRESH]['max-age'])
        self.assertEqual(res.cookies[REFRESH]['path'], '/api/auth/')

    def test_legacy_failure_is_unchanged(self):
        res = login(APIClient(), email='cashier@example.com', password='wrong-password')
        self.assertEqual(res.status_code, 400)
        self.assertFalse(res.data['success'])
        self.assertIn('Invalid email or password.', str(res.data))
        self.assertNotIn(ACCESS, res.cookies)

    def test_legacy_endpoints_keep_working_with_the_session(self):
        client = APIClient()
        login(client, email='cashier@example.com')
        self.assertEqual(client.get('/api/auth/me/').status_code, 200)
        self.assertEqual(client.post('/api/auth/refresh/').status_code, 200)

    def test_owner_pages_are_not_closed_by_an_unverified_email_on_the_api(self):
        """The previous web app has no way to verify: the API must not refuse an owner for it."""
        client = APIClient()
        self.assertEqual(login(client, email='owner@shop.com').status_code, 200)
        self.assertFalse(body(client.get('/api/auth/me/'))['profile_complete'])
        self.assertEqual(client.get('/api/owner/google-emails/').status_code, 200)


class UsernameLoginTests(Base):
    def setUp(self):
        super().setUp()
        self.staff = self.make_user(email='cashier@example.com', roles=[(self.cashier, self.dxb)])

    def test_new_users_get_a_username_from_their_email(self):
        self.assertEqual(self.staff.username, 'cashier')
        self.assertEqual(self.owner.username, 'owner')

    def test_login_by_username_any_case(self):
        for name in ('cashier', 'CASHIER', ' Cashier '):
            res = login(APIClient(), username=name)
            self.assertEqual(res.status_code, 200, name)
            self.assertEqual(body(res)['username'], 'cashier')

    def test_login_by_email_still_works(self):
        self.assertEqual(login(APIClient(), username='cashier@example.com').status_code, 200)
        self.assertEqual(login(APIClient(), email='cashier@example.com').status_code, 200)

    def test_a_user_without_an_email_logs_in_by_username(self):
        user = User.objects.create_user(username='counter1', password=PASSWORD, full_name='Counter')
        self.assertIsNone(user.email)
        res = login(APIClient(), username='counter1')
        self.assertEqual(res.status_code, 200)
        self.assertEqual(body(res)['email'], '')

    def test_errors_are_generic(self):
        wrong = login(APIClient(), username='cashier', password='nope-nope-1')
        unknown = login(APIClient(), username='nobody')
        off = self.make_user(email='off@example.com')
        off.is_active = False
        off.save()
        switched_off = login(APIClient(), username='off')
        for res in (wrong, unknown, switched_off):
            self.assertEqual(res.status_code, 400)
        self.assertEqual(wrong.data['message'], unknown.data['message'])
        self.assertEqual(wrong.data['message'], switched_off.data['message'])
        self.assertEqual(str(wrong.data['errors']), str(unknown.data['errors']))

    def test_an_email_prefix_is_not_a_username(self):
        """The old "first part of the email" guess is gone: only a real username matches."""
        User.objects.filter(pk=self.staff.pk).update(username='till')
        self.assertEqual(login(APIClient(), username='cashier').status_code, 400)
        self.assertEqual(login(APIClient(), username='till').status_code, 200)

    def test_username_is_unique_ignoring_case(self):
        a = User.objects.create_user(username='Dup', password=PASSWORD, full_name='A')
        self.assertEqual(a.username, 'dup')
        with self.assertRaises(IntegrityError), transaction.atomic():
            User.objects.filter(pk=self.staff.pk).update(username='DUP')

    def test_two_users_may_have_no_email(self):
        first = User.objects.create_user(username='n1', password=PASSWORD, full_name='N1')
        second = User.objects.create_user(username='n2', email='', password=PASSWORD, full_name='N2')
        self.assertEqual(User.objects.filter(pk__in=[first.pk, second.pk], email__isnull=True).count(), 2)

    def test_email_stays_unique_ignoring_case(self):
        with self.assertRaises(IntegrityError), transaction.atomic():
            User.objects.filter(pk=self.staff.pk).update(email=self.owner.email.upper())

    def test_email_only_creation_can_still_log_in_after_a_username_collision(self):
        other = self.make_user(email='cashier@other.example')
        self.assertIsNone(other.username)
        res = login(APIClient(), email=other.email)
        self.assertEqual(res.status_code, 200)
        self.assertEqual(body(res)['username'], '')

    def test_createsuperuser_uses_username_and_grants_the_owner_role(self):
        with patch.dict('os.environ', {'DJANGO_SUPERUSER_PASSWORD': PASSWORD}):
            call_command('createsuperuser', interactive=False, username='New.Owner', full_name='New Owner',
                         stdout=StringIO())
        owner = User.objects.get(username='new.owner')
        self.assertIsNone(owner.email)
        self.assertTrue(owner.check_password(PASSWORD))
        res = login(APIClient(), username='NEW.OWNER')
        self.assertEqual(res.status_code, 200)
        self.assertTrue(body(res)['is_owner'])


class LoginIdentifierMigrationTests(TransactionTestCase):
    serialized_rollback = True
    previous = [('accounts', '0005_username')]
    current = [('accounts', '0006_nullable_login_identifiers')]

    def migrate(self, target):
        executor = MigrationExecutor(connection)
        executor.migrate(target)
        return executor.loader.project_state(target).apps

    def setUp(self):
        super().setUp()
        self.addCleanup(self.migrate, self.current)
        self.old_apps = self.migrate(self.previous)

    def test_data_migration_fills_usernames_and_skips_clashes(self):
        migration = importlib.import_module('accounts.migrations.0005_username')
        User = self.old_apps.get_model('accounts', 'User')
        now = timezone.now()
        for i, email in enumerate(['admin@comfort.ae', 'comfort@comfort.ae', 'comfort@other.org', 'bad name@x.com']):
            User.objects.create(email=email, full_name=email, username='', password='!', date_joined=now + timedelta(seconds=i))
        before = {u.email: u.password for u in User.objects.all()}
        migration.fill_usernames(self.old_apps, None)
        by_email = {u.email: u for u in User.objects.all()}
        self.assertEqual(by_email['admin@comfort.ae'].username, 'admin')
        self.assertEqual(by_email['comfort@comfort.ae'].username, 'comfort')
        self.assertEqual(by_email['comfort@other.org'].username, '')   # clash: keeps its email login
        self.assertEqual(by_email['bad name@x.com'].username, '')      # not a usable username
        self.assertEqual(before, {u.email: u.password for u in User.objects.all()})  # passwords untouched

    def test_blank_identifiers_become_null_and_can_be_restored(self):
        OldUser = self.old_apps.get_model('accounts', 'User')
        staff = OldUser.objects.create(username='counter', email='', full_name='Counter', password='!')
        legacy = OldUser.objects.create(username='', email='counter@other.example', full_name='Legacy', password='!')

        NewUser = self.migrate(self.current).get_model('accounts', 'User')
        self.assertEqual(NewUser.objects.values_list('username', 'email').get(pk=staff.pk), ('counter', None))
        self.assertEqual(NewUser.objects.values_list('username', 'email').get(pk=legacy.pk), (None, legacy.email))

        OldUser = self.migrate(self.previous).get_model('accounts', 'User')
        self.assertEqual(OldUser.objects.values_list('username', 'email').get(pk=staff.pk), ('counter', ''))
        self.assertEqual(OldUser.objects.values_list('username', 'email').get(pk=legacy.pk), ('', legacy.email))


class StaySignedInTests(Base):
    def setUp(self):
        super().setUp()
        self.staff = self.make_user(email='cashier@example.com', roles=[(self.cashier, self.dxb)])

    def lifetime(self, res):
        token = RefreshToken(res.cookies[REFRESH].value)
        return timedelta(seconds=token['exp'] - token['iat'])

    def test_ticked_lasts_30_days_with_a_persistent_cookie(self):
        res = login(APIClient(), username='cashier', remember_me=True)
        self.assertEqual(self.lifetime(res), timedelta(days=30))
        self.assertEqual(int(res.cookies[REFRESH]['max-age']), 30 * 24 * 3600)

    def test_not_ticked_lasts_12_hours_and_dies_with_the_browser(self):
        res = login(APIClient(), username='cashier', remember_me=False)
        self.assertEqual(self.lifetime(res), timedelta(hours=12))
        self.assertEqual(res.cookies[REFRESH]['max-age'], '')  # a session cookie
        self.assertEqual(res.cookies[ACCESS]['max-age'], '')

    def test_the_choice_survives_a_refresh(self):
        client = APIClient()
        login(client, username='cashier', remember_me=False)
        res = client.post('/api/auth/refresh/')
        self.assertEqual(res.status_code, 200)
        self.assertEqual(self.lifetime(res), timedelta(hours=12))

        client = APIClient()
        login(client, username='cashier', remember_me=True)
        self.assertEqual(self.lifetime(client.post('/api/auth/refresh/')), timedelta(days=30))


@override_settings(OWNER_GOOGLE_EMAILS=[OWNER_INBOX, 'second@gmail.com'])
class OwnerEmailVerifyTests(Base):
    def setUp(self):
        super().setUp()
        self.client.force_authenticate(self.owner)

    def test_profile_is_incomplete_until_verified(self):
        res = self.client.get('/api/auth/me/')
        self.assertTrue(body(res)['is_owner'])
        self.assertFalse(body(res)['profile_complete'])

    def test_staff_profile_is_complete(self):
        staff = self.make_user(email='cashier@example.com', roles=[(self.cashier, self.dxb)])
        self.client.force_authenticate(staff)
        self.assertTrue(body(self.client.get('/api/auth/me/'))['profile_complete'])

    def test_the_form_is_prefilled_with_the_first_owner_email(self):
        res = self.client.get('/api/auth/owner-email/')
        self.assertEqual(body(res)['suggested_email'], OWNER_INBOX)

    def test_send_then_verify_keeps_legacy_email_login(self):
        res = self.client.post('/api/auth/owner-email/send-code/', {'email': OWNER_INBOX}, format='json')
        self.assertEqual(res.status_code, 200)
        self.assertEqual(len(mail.outbox), 1)
        self.assertEqual(mail.outbox[0].to, [OWNER_INBOX])
        code = code_from_outbox()

        res = self.client.post('/api/auth/owner-email/verify/', {'code': code}, format='json')
        self.assertEqual(res.status_code, 200)
        self.assertTrue(body(res)['profile_complete'])
        self.owner.refresh_from_db()
        self.assertEqual(self.owner.verified_email, OWNER_INBOX)
        self.assertIsNotNone(self.owner.email_verified_at)
        self.assertTrue(AuditLog.objects.filter(action=audit.OWNER_EMAIL_VERIFIED).exists())

        res = login(APIClient(), email=self.owner.email)
        self.assertEqual(res.status_code, 200)
        self.assertEqual(body(res)['id'], str(self.owner.pk))
        self.assertTrue(body(res)['profile_complete'])
        self.assertIn(ACCESS, res.cookies)

    def test_an_email_linked_to_another_owner_is_rejected_and_audited(self):
        other = self.make_user(email='other-owner@example.com', roles=[(self.owner_role, None)])
        link = OwnerEmailLink.objects.create(email=OWNER_INBOX, user=other)
        entry = OwnerGoogleEmail.objects.create(email=OWNER_INBOX, user=other, google_sub='existing-google-id')

        for entry_user in (other, None):  # current entry, then an entry re-added with only the durable link
            with self.subTest(entry_user=entry_user):
                entry.user = entry_user
                entry.google_sub = 'existing-google-id' if entry_user else ''
                entry.save(update_fields=['user', 'google_sub'])
                self.client.post('/api/auth/owner-email/send-code/', {'email': OWNER_INBOX}, format='json')
                res = self.client.post('/api/auth/owner-email/verify/', {'code': code_from_outbox()}, format='json')
                self.assertEqual(res.status_code, 409)
                self.assertIn('already linked to another account', res.data['message'])
                self.owner.refresh_from_db()
                self.assertEqual(self.owner.verified_email, '')
                entry.refresh_from_db()
                self.assertEqual(entry.user, entry_user)
                self.assertEqual(entry.google_sub, 'existing-google-id' if entry_user else '')
                link.refresh_from_db()
                self.assertEqual(link.user, other)
        self.assertEqual(AuditLog.objects.filter(
            actor=self.owner, action=audit.OWNER_EMAIL_LINK_CONFLICT, target=OWNER_INBOX).count(), 2)

    def test_an_unlisted_address_can_be_verified_without_google_access(self):
        email = 'unlisted@gmail.com'
        self.client.post('/api/auth/owner-email/send-code/', {'email': email}, format='json')
        res = self.client.post('/api/auth/owner-email/verify/', {'code': code_from_outbox()}, format='json')
        self.assertEqual(res.status_code, 200)
        self.assertTrue(body(res)['profile_complete'])
        self.assertFalse(OwnerGoogleEmail.objects.filter(email=email).exists())
        self.assertFalse(OwnerEmailLink.objects.filter(email=email).exists())

    def test_a_wrong_code_does_not_verify(self):
        self.client.post('/api/auth/owner-email/send-code/', {'email': OWNER_INBOX}, format='json')
        right = code_from_outbox()
        wrong = '000000' if right != '000000' else '111111'
        self.assertEqual(self.client.post('/api/auth/owner-email/verify/', {'code': wrong}, format='json').status_code, 400)
        self.owner.refresh_from_db()
        self.assertEqual(self.owner.verified_email, '')

    def test_staff_cannot_use_the_owner_email_steps(self):
        staff = self.make_user(email='cashier@example.com', roles=[(self.cashier, self.dxb)])
        self.client.force_authenticate(staff)
        self.assertEqual(self.client.post('/api/auth/owner-email/send-code/', {'email': OWNER_INBOX}, format='json').status_code, 403)
        self.assertEqual(len(mail.outbox), 0)


@override_settings(OWNER_GOOGLE_EMAILS=['fallback@gmail.com'])
class ForgotPasswordTests(Base):
    def setUp(self):
        super().setUp()
        self.staff = self.make_user(email='cashier@example.com', roles=[(self.cashier, self.dxb)])
        self.anon = APIClient()
        self.verify_owner()

    def verify_owner(self, email=OWNER_INBOX):
        self.owner.verified_email = email
        self.owner.email_verified_at = timezone.now() if email else None
        self.owner.save(update_fields=['verified_email', 'email_verified_at'])

    def forgot(self, name):
        return self.anon.post('/api/auth/forgot-password/', {'username': name}, format='json')

    def confirm(self, name, code, password=NEW_PASSWORD):
        return self.anon.post('/api/auth/forgot-password/confirm/',
                              {'username': name, 'code': code, 'new_password': password}, format='json')

    def test_staff_code_goes_to_the_owner_not_the_staff_member(self):
        res = self.forgot('cashier')
        self.assertEqual(res.status_code, 200)
        self.assertEqual(len(mail.outbox), 1)
        self.assertEqual(mail.outbox[0].to, [OWNER_INBOX])
        self.assertNotIn('cashier@example.com', mail.outbox[0].to)
        self.assertIn('cashier@example.com', mail.outbox[0].body)  # names the account that asked

    def test_owner_code_goes_to_the_owners_verified_email(self):
        self.forgot('owner')
        self.assertEqual(mail.outbox[0].to, [OWNER_INBOX])
        self.assertIn('owner@shop.com', mail.outbox[0].body)

    def test_unverified_settings_address_never_receives_a_reset_code(self):
        self.verify_owner(email='')
        owner_access.ensure_seeded()
        self.assertTrue(OwnerGoogleEmail.objects.filter(email='fallback@gmail.com').exists())
        self.forgot('cashier')
        self.assertEqual(len(mail.outbox), 0)
        self.assertFalse(EmailCode.objects.exists())
        self.assertEqual(AuditLog.objects.get(action=audit.PASSWORD_RESET_REQUESTED).detail, 'no_owner_inbox')

    def test_answer_is_generic_after_the_seeded_allow_list_is_emptied(self):
        self.verify_owner(email='')
        owner_access.ensure_seeded()
        owner_access.remove_email(self.owner, OwnerGoogleEmail.objects.get(email='fallback@gmail.com'))
        self.assertFalse(OwnerGoogleEmail.objects.exists())
        known, unknown = self.forgot('cashier'), self.forgot('nobody-here')
        self.assertEqual(known.status_code, 200)
        self.assertEqual(unknown.status_code, 200)
        self.assertEqual(known.data, unknown.data)
        self.assertEqual(len(mail.outbox), 0)
        self.assertFalse(EmailCode.objects.exists())
        row = AuditLog.objects.get(action=audit.PASSWORD_RESET_REQUESTED)
        self.assertEqual((row.target, row.detail), (self.staff.email, 'no_owner_inbox'))

    def test_full_reset_sets_the_password_ends_sessions_and_is_audited(self):
        staff_client = APIClient()
        login(staff_client, username='cashier')
        old_refresh = staff_client.cookies[REFRESH].value
        version = User.objects.get(pk=self.staff.pk).token_version

        self.forgot('cashier')
        res = self.confirm('cashier', code_from_outbox())
        self.assertEqual(res.status_code, 200)

        self.staff.refresh_from_db()
        self.assertTrue(self.staff.check_password(NEW_PASSWORD))
        self.assertGreater(self.staff.token_version, version)
        self.assertEqual(staff_client.get('/api/auth/me/').status_code, 401)
        self.assertEqual(staff_client.post('/api/auth/refresh/').status_code, 401)
        reuse = APIClient()
        reuse.cookies[REFRESH] = old_refresh
        self.assertEqual(reuse.post('/api/auth/refresh/').status_code, 401)
        self.assertEqual(login(APIClient(), username='cashier', password=NEW_PASSWORD).status_code, 200)
        self.assertEqual(login(APIClient(), username='cashier').status_code, 400)
        done = AuditLog.objects.get(action=audit.PASSWORD_RESET_DONE)
        self.assertEqual(done.actor, self.staff)
        self.assertNotIn(NEW_PASSWORD, done.detail + done.target)
        self.assertTrue(AuditLog.objects.filter(action=audit.PASSWORD_RESET_REQUESTED).exists())

    def test_owner_can_reset_their_own_password(self):
        self.forgot('owner')
        self.assertEqual(self.confirm('owner', code_from_outbox()).status_code, 200)
        self.assertEqual(login(APIClient(), username='owner', password=NEW_PASSWORD).status_code, 200)

    def test_the_new_password_must_pass_the_policy(self):
        self.forgot('cashier')
        res = self.confirm('cashier', code_from_outbox(), password='123')
        self.assertEqual(res.status_code, 400)
        self.staff.refresh_from_db()
        self.assertTrue(self.staff.check_password(PASSWORD))

    def test_a_code_works_once(self):
        self.forgot('cashier')
        code = code_from_outbox()
        self.assertEqual(self.confirm('cashier', code).status_code, 200)
        self.assertEqual(self.confirm('cashier', code, password='Another-pass-9753').status_code, 400)

    def test_code_expires_after_10_minutes(self):
        self.forgot('cashier')
        code = code_from_outbox()
        EmailCode.objects.update(expires_at=timezone.now() - timedelta(seconds=1))
        self.assertEqual(self.confirm('cashier', code).status_code, 400)
        self.staff.refresh_from_db()
        self.assertTrue(self.staff.check_password(PASSWORD))

    def test_code_lifetime_is_10_minutes(self):
        self.assertEqual(codes.CODE_LIFETIME, timedelta(minutes=10))
        self.forgot('cashier')
        row = EmailCode.objects.get()
        self.assertAlmostEqual((row.expires_at - row.created_at).total_seconds(), 600, delta=5)

    def test_codes_are_stored_hashed(self):
        self.forgot('cashier')
        code = code_from_outbox()
        row = EmailCode.objects.get()
        self.assertNotEqual(row.code_hash, code)
        self.assertNotIn(code, row.code_hash + row.email)

    def test_five_wrong_tries_kill_the_code_even_for_the_right_one(self):
        self.forgot('cashier')
        right = code_from_outbox()
        wrong = '000000' if right != '000000' else '111111'
        for _ in range(codes.MAX_ATTEMPTS):
            self.assertEqual(self.confirm('cashier', wrong).status_code, 400)
        self.assertEqual(self.confirm('cashier', right).status_code, 400)
        self.staff.refresh_from_db()
        self.assertTrue(self.staff.check_password(PASSWORD))

    def test_a_new_code_replaces_the_old_one(self):
        self.forgot('cashier')
        first = code_from_outbox()
        self.forgot('cashier')
        second = code_from_outbox()
        if first != second:
            self.assertEqual(self.confirm('cashier', first).status_code, 400)
        self.assertEqual(self.confirm('cashier', second).status_code, 200)

    def test_per_account_limit_on_codes(self):
        for _ in range(codes.MAX_CODES_PER_HOUR + 3):
            self.assertEqual(self.forgot('cashier').status_code, 200)  # always the same answer
        self.assertEqual(len(mail.outbox), codes.MAX_CODES_PER_HOUR)

    def test_per_ip_rate_limit(self):
        cache.clear()
        statuses = [self.forgot(f'person{i}').status_code for i in range(12)]
        self.assertEqual(statuses[:10], [200] * 10)
        self.assertEqual(statuses[10:], [429, 429])

    def test_google_only_owner_gets_no_code(self):
        User.objects.filter(pk=self.owner.pk).update(google_only=True)
        self.assertEqual(self.forgot('owner').status_code, 200)
        self.assertEqual(len(mail.outbox), 0)

    def test_a_switched_off_account_gets_no_code(self):
        User.objects.filter(pk=self.staff.pk).update(is_active=False)
        self.forgot('cashier')
        self.assertEqual(len(mail.outbox), 0)


class OwnerEditsUsersTests(Base):
    def setUp(self):
        super().setUp()
        self.staff = self.make_user(email='cashier@example.com', roles=[(self.cashier, self.dxb)])
        self.client.force_authenticate(self.owner)
        self.url = f'/api/users/{self.staff.id}/'

    def patch(self, **data):
        return self.client.patch(self.url, data, format='json')

    def test_owner_changes_profile_fields_and_every_change_is_audited(self):
        res = self.patch(username='till1', full_name='New Name', phone='0501234567', email='')
        self.assertEqual(res.status_code, 200, res.data)
        self.staff.refresh_from_db()
        self.assertEqual((self.staff.username, self.staff.full_name, self.staff.phone, self.staff.email),
                         ('till1', 'New Name', '0501234567', None))
        self.assertEqual(body(res)['email'], '')
        row = AuditLog.objects.get(action=audit.USER_UPDATED)
        self.assertEqual(row.actor, self.owner)
        for field in ('username', 'email', 'name', 'phone'):
            self.assertIn(field, row.detail)

    def test_username_change_bumps_token_version_and_ends_sessions(self):
        client = APIClient()
        login(client, username='cashier')
        version = User.objects.get(pk=self.staff.pk).token_version
        self.assertEqual(self.patch(username='till1').status_code, 200)
        self.assertGreater(User.objects.get(pk=self.staff.pk).token_version, version)
        self.assertEqual(client.get('/api/auth/me/').status_code, 401)
        self.assertEqual(login(APIClient(), username='cashier').status_code, 400)
        self.assertEqual(login(APIClient(), username='till1').status_code, 200)

    def test_role_change_bumps_token_version(self):
        version = User.objects.get(pk=self.staff.pk).token_version
        res = self.patch(roles=[{'role': str(self.manager.id), 'branch': str(self.dxb.id)}])
        self.assertEqual(res.status_code, 200, res.data)
        self.assertGreater(User.objects.get(pk=self.staff.pk).token_version, version)
        self.assertIn('roles', AuditLog.objects.get(action=audit.USER_UPDATED).detail)

    def test_other_changes_keep_sessions(self):
        version = User.objects.get(pk=self.staff.pk).token_version
        self.assertEqual(self.patch(phone='0509999999').status_code, 200)
        self.assertEqual(User.objects.get(pk=self.staff.pk).token_version, version)

    def test_switching_a_user_off_ends_sessions_and_is_audited(self):
        client = APIClient()
        login(client, username='cashier')
        self.assertEqual(self.patch(is_active=False).status_code, 200)
        self.assertEqual(client.get('/api/auth/me/').status_code, 401)
        self.assertIn('active', AuditLog.objects.get(action=audit.USER_UPDATED).detail)

    def test_username_must_be_unique_and_valid(self):
        self.make_user(email='taken@example.com')
        self.assertEqual(self.patch(username='TAKEN').status_code, 400)
        self.assertEqual(self.patch(username='has space').status_code, 400)

    def test_a_user_needs_a_username_or_an_email(self):
        self.assertEqual(self.patch(username='', email='').status_code, 400)

    def test_only_an_owner_changes_usernames(self):
        admin = self.make_user(email='admin@example.com', roles=[(self.admin, None)])
        self.client.force_authenticate(admin)
        self.assertEqual(self.patch(username='sneaky').status_code, 403)
        self.staff.refresh_from_db()
        self.assertEqual(self.staff.username, 'cashier')

    def test_create_without_an_email(self):
        res = self.client.post('/api/users/', {
            'username': 'counter2', 'full_name': 'Counter Two', 'password': 'Str0ng-pass-123',
            'roles': [{'role': str(self.cashier.id), 'branch': str(self.dxb.id)}],
        }, format='json')
        self.assertEqual(res.status_code, 201, res.data)
        self.assertEqual(login(APIClient(), username='counter2').status_code, 200)
        self.assertTrue(AuditLog.objects.filter(action=audit.USER_UPDATED, detail='User created.').exists())
