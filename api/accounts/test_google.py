"""Owner sign-in with Google and the owner list. Google itself is never called: its answers are mocked."""
import base64
import hashlib
import http.client
import time
from types import SimpleNamespace
from unittest import mock
from urllib.parse import parse_qs, urlparse

import jwt
from cryptography.hazmat.primitives.asymmetric import rsa
from django.conf import settings
from django.core import mail
from django.test import SimpleTestCase, override_settings
from rest_framework.test import APIClient

from roles.models import UserRole
from . import audit, google
from .models import AuditLog, OwnerEmailLink, OwnerGoogleEmail, User
from .serializers import OwnerGoogleEmailSerializer
from .test_management import ADMIN_CODES, PASSWORD, Base, make_role
from .tests import body

ACCESS = settings.AUTH_COOKIE['ACCESS_NAME']
REFRESH = settings.AUTH_COOKIE['REFRESH_NAME']

GOOGLE = {
    'CLIENT_ID': 'test-client-id.apps.googleusercontent.com',
    'CLIENT_SECRET': 'test-client-secret',
    'REDIRECT_URI': 'https://shop.example.com/api/auth/google/callback/',
}
BOSS = 'boss@example.com'  # made-up addresses only
CONFIG = google.Config(GOOGLE['CLIENT_ID'], GOOGLE['CLIENT_SECRET'], GOOGLE['REDIRECT_URI'])

START = '/api/auth/google/start/'
CALLBACK = '/api/auth/google/callback/'
EMAILS = '/api/owner/google-emails/'


def claims_for(email=BOSS, verified=True, name='The Boss', sub='google-id-1', hd='auto'):
    """ID token claims. By default the account is a Workspace one whose hosted domain (`hd`) is the address's own
    domain; pass hd=None for an account without one (a plain Gmail or other third-party account)."""
    claims = {'sub': sub, 'email': email, 'email_verified': verified, 'name': name}
    if hd == 'auto':
        hd = email.rpartition('@')[2]
    if hd is not None:
        claims['hd'] = hd
    return claims


def actions(target=None):
    rows = AuditLog.objects.all() if target is None else AuditLog.objects.filter(target=target)
    return sorted(rows.values_list('action', flat=True))


@override_settings(GOOGLE_OAUTH=GOOGLE, OWNER_GOOGLE_EMAILS=[BOSS])
class GoogleSignInTests(Base):
    def start(self, client=None):
        """Begin a sign-in; returns what was sent to Google (state, nonce, code_challenge, ...)."""
        res = (client or self.client).get(START)
        self.assertEqual(res.status_code, 302)
        return {key: values[0] for key, values in parse_qs(urlparse(res['Location']).query).items()}

    def callback(self, claims, state, client=None, code='one-time-code'):
        with mock.patch('accounts.google.exchange_code', return_value='raw-id-token') as exchange, \
                mock.patch('accounts.google.verify_id_token', return_value=claims) as verify:
            res = (client or self.client).get(CALLBACK, {'code': code, 'state': state})
        return res, exchange, verify

    def sign_in(self, claims=None, client=None):
        sent = self.start(client)
        return self.callback(claims or claims_for(), sent['state'], client)[0]

    def assert_refused(self, res, reason, logged=1, email='', detail_has=''):
        """Sent back to the login page with no login cookies, and written to the audit log `logged` times."""
        self.assertEqual(res.status_code, 302)
        self.assertEqual(res['Location'], f'/login?google={reason}')
        self.assertNotIn(ACCESS, res.cookies)
        self.assertNotIn(REFRESH, res.cookies)
        rows = AuditLog.objects.filter(action=audit.OWNER_SIGN_IN_REFUSED)
        self.assertEqual([(row.actor, row.target) for row in rows], [(None, email)] * logged)
        for row in rows:  # says why, and never holds what Google sent
            self.assertTrue(row.detail)
            self.assertIn(detail_has, row.detail)
            self.assertNotIn('one-time-code', row.detail)
            self.assertNotIn('raw-id-token', row.detail)

    def test_config_says_enabled(self):
        res = self.client.get('/api/auth/google/')
        self.assertEqual(res.status_code, 200)
        self.assertEqual(body(res), {'enabled': True})

    def test_start_sends_the_browser_to_google_with_pkce_state_and_nonce(self):
        res = self.client.get(START)
        self.assertEqual(res.status_code, 302)
        self.assertTrue(res['Location'].startswith(google.AUTH_URL + '?'))
        sent = {key: values[0] for key, values in parse_qs(urlparse(res['Location']).query).items()}
        self.assertEqual(sent['client_id'], GOOGLE['CLIENT_ID'])
        self.assertEqual(sent['redirect_uri'], GOOGLE['REDIRECT_URI'])
        self.assertEqual(sent['response_type'], 'code')
        self.assertEqual(sent['code_challenge_method'], 'S256')
        self.assertIn('openid', sent['scope'].split())
        self.assertGreaterEqual(len(sent['state']), 32)
        self.assertGreaterEqual(len(sent['nonce']), 32)
        self.assertNotIn(GOOGLE['CLIENT_SECRET'], res['Location'])

        cookie = res.cookies[google.FLOW_COOKIE]
        self.assertTrue(cookie['httponly'])
        self.assertEqual(cookie['path'], google.FLOW_COOKIE_PATH)
        flow = google.unpack_flow(cookie.value)
        self.assertEqual((flow.state, flow.nonce), (sent['state'], sent['nonce']))
        challenge = base64.urlsafe_b64encode(hashlib.sha256(flow.verifier.encode()).digest()).rstrip(b'=').decode()
        self.assertEqual(sent['code_challenge'], challenge)

    def test_allowed_email_first_sign_in_creates_one_owner_account(self):
        sent = self.start()
        flow = google.unpack_flow(self.client.cookies[google.FLOW_COOKIE].value)
        res, exchange, verify = self.callback(claims_for(email='Boss@Example.com'), sent['state'])

        self.assertEqual(res.status_code, 302)
        self.assertEqual(res['Location'], '/')
        self.assertTrue(res.cookies[ACCESS]['httponly'])
        self.assertTrue(res.cookies[REFRESH]['httponly'])
        exchange.assert_called_once_with(CONFIG, 'one-time-code', flow.verifier)  # PKCE verifier of this attempt
        verify.assert_called_once_with(CONFIG, 'raw-id-token', flow.nonce)       # nonce of this attempt

        user = User.objects.get(email=BOSS)
        self.assertEqual(user.full_name, 'The Boss')
        self.assertFalse(user.has_usable_password())  # Google is the only way in
        self.assertEqual(list(UserRole.objects.filter(user=user).values_list('role__name', 'branch')), [('Owner', None)])
        me = self.client.get('/api/auth/me/')
        self.assertEqual(me.status_code, 200)
        self.assertTrue(body(me)['is_owner'])
        self.assertEqual(actions(BOSS), [audit.OWNER_EMAIL_SEEDED, audit.OWNER_ACCOUNT_CREATED,
                                         audit.OWNER_GOOGLE_ENROLLED, audit.OWNER_SIGNED_IN])
        self.assertEqual(OwnerGoogleEmail.objects.get(email=BOSS).google_sub, 'google-id-1')
        self.assertEqual(AuditLog.objects.get(action=audit.OWNER_SIGNED_IN).actor, user)

    @override_settings(OWNER_GOOGLE_EMAILS=['boss@gmail.com'])
    def test_verified_gmail_signs_in_as_the_same_password_owner(self):
        self.owner.username = 'comfort'
        self.owner.email = None
        self.owner.token_version = 2
        self.owner.save(update_fields=['username', 'email', 'token_version'])
        password_client = APIClient()
        login = password_client.post('/api/auth/login/', {'username': 'comfort', 'password': PASSWORD})
        self.assertEqual(login.status_code, 200)
        self.assertFalse(body(login)['profile_complete'])

        email = 'boss@gmail.com'
        sent = password_client.post('/api/auth/owner-email/send-code/', {'email': email})
        self.assertEqual(sent.status_code, 200)
        self.assertEqual(mail.outbox[-1].to, [email])
        code = next(word for word in mail.outbox[-1].body.split() if len(word) == 6 and word.isdigit())
        verified = password_client.post('/api/auth/owner-email/verify/', {'code': code})
        self.assertEqual(verified.status_code, 200)
        self.assertTrue(body(verified)['profile_complete'])

        entry = OwnerGoogleEmail.objects.get(email=email)
        self.assertEqual(entry.user, self.owner)
        self.assertEqual(entry.google_sub, '')
        self.assertEqual(OwnerEmailLink.objects.get(email=email).user, self.owner)

        google_client = APIClient()
        self.assert_refused(self.sign_in(claims_for(email=email, hd=None, verified=False), google_client),
                            'unverified', email=email)
        res = self.sign_in(claims_for(email=email, hd=None), google_client)
        self.assertEqual(res['Location'], '/')
        me = google_client.get('/api/auth/me/')
        self.assertEqual(me.status_code, 200)
        self.assertEqual(body(me)['id'], str(self.owner.pk))
        entry.refresh_from_db()
        self.assertEqual(entry.google_sub, 'google-id-1')
        self.assertFalse(AuditLog.objects.filter(action=audit.OWNER_ACCOUNT_CREATED).exists())

        self.owner.refresh_from_db()
        self.assertFalse(self.owner.google_only)
        self.assertEqual(self.owner.token_version, 2)
        self.assertEqual(APIClient().post('/api/auth/login/', {'username': 'comfort', 'password': PASSWORD}).status_code,
                         200)

    def test_second_sign_in_uses_the_same_account(self):
        self.sign_in()
        res = self.sign_in(client=APIClient())
        self.assertEqual(res['Location'], '/')
        self.assertEqual(User.objects.filter(email=BOSS).count(), 1)
        self.assertEqual(AuditLog.objects.filter(action=audit.OWNER_ACCOUNT_CREATED).count(), 1)

    def test_another_google_account_with_the_same_email_is_refused(self):
        self.sign_in()  # the first sign-in ties the entry to google-id-1
        impostor = APIClient()
        res = self.sign_in(claims_for(sub='google-id-2'), client=impostor)
        self.assert_refused(res, 'other_google', email=BOSS)
        self.assertEqual(impostor.get('/api/auth/me/').status_code, 401)
        self.assertEqual(OwnerGoogleEmail.objects.get(email=BOSS).google_sub, 'google-id-1')
        self.assertEqual(User.objects.filter(email=BOSS).count(), 1)
        # the enrolled account still gets in
        self.assertEqual(self.sign_in(client=APIClient())['Location'], '/')
        self.assertEqual(AuditLog.objects.filter(action=audit.OWNER_GOOGLE_ENROLLED).count(), 1)

    def test_first_sign_in_needs_an_address_google_vouches_for(self):
        # a third-party address (not Gmail) with no matching hosted domain: refused and audited
        for attempt, hd in enumerate((None, '', 'other.example.org'), start=1):
            res = self.sign_in(claims_for(hd=hd), client=APIClient())
            self.assert_refused(res, 'not_authoritative', logged=attempt, email=BOSS)
        self.assertFalse(User.objects.filter(email=BOSS).exists())
        self.assertEqual(OwnerGoogleEmail.objects.get(email=BOSS).google_sub, '')
        # the hosted domain of the token is the address's own domain: accepted
        self.assertEqual(self.sign_in(claims_for(hd='Example.COM'), client=APIClient())['Location'], '/')
        self.assertEqual(OwnerGoogleEmail.objects.get(email=BOSS).google_sub, 'google-id-1')

    def test_gmail_addresses_need_no_hosted_domain(self):
        for email in ('boss@gmail.com', 'boss@googlemail.com'):
            with self.subTest(email=email), override_settings(OWNER_GOOGLE_EMAILS=[email]):
                OwnerGoogleEmail.objects.all().delete()
                AuditLog.objects.all().delete()  # so the list is seeded again from the settings
                res = self.sign_in(claims_for(email=email, hd=None), client=APIClient())
                self.assertEqual(res['Location'], '/')
                self.assertEqual(OwnerGoogleEmail.objects.get(email=email).google_sub, 'google-id-1')

    def test_gmail_lookalike_domains_are_not_trusted(self):
        with override_settings(OWNER_GOOGLE_EMAILS=['boss@notgmail.com']):
            res = self.sign_in(claims_for(email='boss@notgmail.com', hd=None))
        self.assert_refused(res, 'not_authoritative', email='boss@notgmail.com')

    def test_the_address_check_is_for_the_first_sign_in_only(self):
        self.sign_in()  # enrolled with a hosted domain
        again = self.sign_in(claims_for(hd=None), client=APIClient())
        self.assertEqual(again['Location'], '/')

    def test_a_token_response_cut_short_is_a_refused_sign_in(self):
        sent = self.start()
        response = mock.MagicMock()
        response.__enter__.return_value.read.side_effect = http.client.IncompleteRead(b'{"id_tok')
        with mock.patch('accounts.google.urllib.request.urlopen', return_value=response):
            res = self.client.get(CALLBACK, {'code': 'one-time-code', 'state': sent['state']})
        self.assert_refused(res, 'failed', detail_has='IncompleteRead')
        self.assertEqual(res.cookies[google.FLOW_COOKIE].value, '')  # the attempt's cookie is removed
        self.assertEqual(self.client.get('/api/auth/me/').status_code, 401)

    def test_token_without_a_google_id_is_refused(self):
        for sub in ('', None):
            res = self.sign_in(claims_for(sub=sub), client=APIClient())
            self.assertEqual(res['Location'], '/login?google=unverified')
        self.assertEqual(OwnerGoogleEmail.objects.get(email=BOSS).google_sub, '')

    def test_refused_first_callback_does_not_undo_the_first_use_copy(self):
        res = self.sign_in(claims_for(email='stranger@example.com'))  # the very first use of the list
        self.assert_refused(res, 'not_allowed', email='stranger@example.com')
        self.assertEqual(list(OwnerGoogleEmail.objects.values_list('email', flat=True)), [BOSS])
        self.assertEqual(AuditLog.objects.filter(action=audit.OWNER_EMAIL_SEEDED).count(), 1)
        # so a later change of the settings cannot replace the list
        with override_settings(OWNER_GOOGLE_EMAILS=['stranger@example.com']):
            again = self.sign_in(claims_for(email='stranger@example.com'), client=APIClient())
        self.assertEqual(again['Location'], '/login?google=not_allowed')
        self.assertEqual(list(OwnerGoogleEmail.objects.values_list('email', flat=True)), [BOSS])

    def test_listed_owner_with_a_password_account_uses_that_account(self):
        OwnerGoogleEmail.objects.create(email=self.owner.email)
        res = self.sign_in(claims_for(email=self.owner.email))
        self.assertEqual(res['Location'], '/')
        self.assertEqual(body(self.client.get('/api/auth/me/'))['id'], str(self.owner.id))
        self.assertTrue(User.objects.get(pk=self.owner.pk).has_usable_password())  # password login unchanged

    def test_email_not_on_the_list_is_refused(self):
        res = self.sign_in(claims_for(email='stranger@example.com'))
        self.assert_refused(res, 'not_allowed', email='stranger@example.com')
        self.assertFalse(User.objects.filter(email='stranger@example.com').exists())
        self.assertEqual(self.client.get('/api/auth/me/').status_code, 401)

    def test_unverified_email_is_refused_even_when_listed(self):
        for attempt, verified in enumerate((False, None, 'true', 1), start=1):  # only a real `true` counts
            res = self.sign_in(claims_for(verified=verified), client=APIClient())
            self.assert_refused(res, 'unverified', logged=attempt, email=BOSS)
        self.assertFalse(User.objects.filter(email=BOSS).exists())

    def test_bad_state_is_refused_before_google_is_asked(self):
        self.start()
        res, exchange, verify = self.callback(claims_for(), 'not-the-state-we-sent')
        self.assert_refused(res, 'failed')
        exchange.assert_not_called()
        verify.assert_not_called()
        self.assertFalse(User.objects.filter(email=BOSS).exists())
        self.assertEqual(actions(), [audit.OWNER_SIGN_IN_REFUSED])  # nothing else happened, not even the first-use copy

    def test_callback_without_a_started_sign_in_is_refused(self):
        res, exchange, _ = self.callback(claims_for(), 'any-state', client=APIClient())
        self.assert_refused(res, 'failed')
        exchange.assert_not_called()

    def test_changed_flow_cookie_is_refused(self):
        sent = self.start()
        self.client.cookies[google.FLOW_COOKIE] = self.client.cookies[google.FLOW_COOKIE].value + 'x'
        res, exchange, _ = self.callback(claims_for(), sent['state'])
        self.assert_refused(res, 'failed')
        exchange.assert_not_called()

    def test_one_attempt_cannot_be_used_twice(self):
        sent = self.start()
        self.assertEqual(self.callback(claims_for(), sent['state'])[0]['Location'], '/')
        again, exchange, _ = self.callback(claims_for(), sent['state'])
        self.assert_refused(again, 'failed')
        exchange.assert_not_called()

    def test_cancelled_at_google_is_refused(self):
        sent = self.start()
        res = self.client.get(CALLBACK, {'error': 'access_denied', 'state': sent['state']})
        self.assert_refused(res, 'failed')

    def test_failed_exchange_or_token_check_is_refused(self):
        for attempt, target in enumerate(('accounts.google.exchange_code', 'accounts.google.verify_id_token'), start=1):
            client = APIClient()
            sent = self.start(client)
            with mock.patch('accounts.google.exchange_code', return_value='raw-id-token'), \
                    mock.patch('accounts.google.verify_id_token', return_value=claims_for()), \
                    mock.patch(target, side_effect=google.GoogleSignInError('made-up failure')), \
                    self.assertLogs('accounts.google_views', level='WARNING'):
                res = client.get(CALLBACK, {'code': 'one-time-code', 'state': sent['state']})
            self.assert_refused(res, 'failed', logged=attempt)
        self.assertFalse(User.objects.filter(email=BOSS).exists())

    def test_listed_email_of_a_staff_account_is_not_made_owner(self):
        staff = self.make_user(email='cashier@example.com', roles=[(self.cashier, self.dxb)])
        OwnerGoogleEmail.objects.create(email=staff.email)
        res = self.sign_in(claims_for(email=staff.email))
        self.assert_refused(res, 'account', email=staff.email)
        self.assertFalse(UserRole.objects.filter(user=staff, role=self.owner_role).exists())
        self.assertEqual(OwnerGoogleEmail.objects.get(email=staff.email).google_sub, '')  # a refusal ties nothing

    def test_switched_off_owner_account_is_refused(self):
        self.sign_in()
        User.objects.filter(email=BOSS).update(is_active=False)
        res = self.sign_in(client=APIClient())
        self.assert_refused(res, 'account', email=BOSS)
        self.assertFalse(User.objects.get(email=BOSS).is_active)  # signing in never switches it back on

    def test_staff_password_login_still_works(self):
        staff = self.make_user(email='cashier@example.com', roles=[(self.cashier, self.dxb)])
        res = self.client.post('/api/auth/login/', {'email': staff.email, 'password': PASSWORD}, format='json')
        self.assertEqual(res.status_code, 200)
        self.assertFalse(body(res)['is_owner'])
        self.assertEqual(actions(), [])  # password login is not part of this audit trail


class GoogleNotConfiguredTests(Base):
    """Without the settings nothing crashes: the button is hidden and the endpoints say 503."""

    def assert_off(self):
        self.assertEqual(body(self.client.get('/api/auth/google/')), {'enabled': False})
        for url in (START, CALLBACK + '?code=x&state=y'):
            res = self.client.get(url)
            self.assertEqual(res.status_code, 503)
            self.assertFalse(res.data['success'])
            self.assertEqual(res.data['errors'][0]['error_code'], 'NOT_CONFIGURED')
            self.assertNotIn(ACCESS, res.cookies)

    def test_default_settings(self):
        self.assert_off()

    def test_any_missing_setting_keeps_it_off(self):
        for missing in GOOGLE:
            with self.subTest(missing=missing), override_settings(GOOGLE_OAUTH={**GOOGLE, missing: ''}):
                self.assert_off()


class IdTokenCheckTests(SimpleTestCase):
    """verify_id_token with a real signature check: tokens signed here by a made-up key instead of Google's."""

    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        cls.key = rsa.generate_private_key(public_exponent=65537, key_size=2048)
        cls.other_key = rsa.generate_private_key(public_exponent=65537, key_size=2048)

    def token(self, key=None, algorithm='RS256', **changes):
        now = int(time.time())
        claims = {
            'iss': 'https://accounts.google.com', 'aud': GOOGLE['CLIENT_ID'], 'sub': '1234567890',
            'iat': now, 'exp': now + 300, 'nonce': 'the-nonce', 'email': BOSS, 'email_verified': True,
            **changes,
        }
        claims = {name: value for name, value in claims.items() if value is not None}
        return jwt.encode(claims, key or self.key, algorithm=algorithm, headers={'kid': 'test-key'})

    def verify(self, token, nonce='the-nonce'):
        keys = SimpleNamespace(get_signing_key_from_jwt=lambda _token: SimpleNamespace(key=self.key.public_key()))
        with mock.patch('accounts.google._jwks_client', return_value=keys):
            return google.verify_id_token(CONFIG, token, nonce)

    def test_good_token_gives_its_claims(self):
        claims = self.verify(self.token())
        self.assertEqual((claims['email'], claims['email_verified']), (BOSS, True))

    def test_rejected_tokens(self):
        now = int(time.time())
        bad = {
            'signed by someone else': self.token(key=self.other_key),
            'made for another app': self.token(aud='another-client-id'),
            'not issued by Google': self.token(iss='https://accounts.example.com'),
            'expired': self.token(iat=now - 7200, exp=now - 3600),
            'no expiry': self.token(exp=None),
            'another attempt (nonce)': self.token(nonce='another-nonce'),
            'no nonce': self.token(nonce=None),
            'not RS256': self.token(key='a-shared-secret-that-is-long-enough-0123456789', algorithm='HS256'),
            'not a token': 'not-a-token',
        }
        for why, token in bad.items():
            with self.subTest(why=why), self.assertRaises(google.GoogleSignInError):
                self.verify(token)

    def test_empty_expected_nonce_never_matches(self):
        with self.assertRaises(google.GoogleSignInError):
            self.verify(self.token(nonce=''), nonce='')


@override_settings(GOOGLE_OAUTH=GOOGLE, OWNER_GOOGLE_EMAILS=[BOSS])
class OwnerEmailListTests(Base):
    def google_sign_in(self, client, email=BOSS, sub='google-id-1'):
        """One whole Google sign-in for `email`; returns the callback's answer."""
        sent = {k: v[0] for k, v in parse_qs(urlparse(client.get(START)['Location']).query).items()}
        with mock.patch('accounts.google.exchange_code', return_value='raw-id-token'), \
                mock.patch('accounts.google.verify_id_token', return_value=claims_for(email=email, sub=sub)):
            return client.get(CALLBACK, {'code': 'c', 'state': sent['state']})

    def google_owner(self, email=BOSS):
        """An owner account as the first Google sign-in makes it, with its own logged-in client."""
        client = APIClient()
        self.assertEqual(self.google_sign_in(client, email)['Location'], '/')
        return User.objects.get(email=email), client

    def add(self, email):
        """The owner puts an email on the list."""
        self.as_owner()
        res = self.client.post(EMAILS, {'email': email}, format='json')
        self.assertEqual(res.status_code, 201)
        return body(res)

    def entry(self, email):
        return OwnerGoogleEmail.objects.get(email=email)

    def client_as_owner(self):
        self.as_owner()
        return self.client

    def test_first_use_copies_the_settings_list_once(self):
        self.as_owner()
        res = self.client.get(EMAILS)
        self.assertEqual(res.status_code, 200)
        self.assertEqual([(row['email'], row['added_by_name'], row['is_you'], row['enrolled']) for row in body(res)],
                         [(BOSS, None, False, False)])
        self.assertNotIn('google_sub', body(res)[0])
        self.client.get(EMAILS)
        seeded = AuditLog.objects.filter(action=audit.OWNER_EMAIL_SEEDED)
        self.assertEqual([(row.actor, row.actor_email, row.target) for row in seeded], [(None, '', BOSS)])

        # once removed, the settings do not bring it back
        self.assertEqual(self.client.delete(f'{EMAILS}{self.entry(BOSS).id}/').status_code, 200)
        self.assertEqual(body(self.client.get(EMAILS)), [])

    def test_owner_adds_an_email_and_it_is_logged(self):
        self.as_owner()
        res = self.client.post(EMAILS, {'email': '  Salman@Example.com '}, format='json')
        self.assertEqual(res.status_code, 201)
        self.assertEqual(body(res)['email'], 'salman@example.com')
        self.assertEqual(body(res)['added_by_name'], 'Owner')
        row = AuditLog.objects.get(action=audit.OWNER_EMAIL_ADDED)
        self.assertEqual((row.actor, row.actor_email, row.target), (self.owner, self.owner.email, 'salman@example.com'))
        self.assertIsNotNone(row.created_at)

    def test_add_rejects_duplicates_and_bad_emails(self):
        self.as_owner()  # the very first call is an add: the settings list is copied in before it is checked
        for email, code in ((BOSS.upper(), 'DUPLICATE'), ('not-an-email', 'VALIDATION_ERROR'), ('', 'REQUIRED')):
            res = self.client.post(EMAILS, {'email': email}, format='json')
            self.assertEqual(res.status_code, 400)
            self.assertEqual(res.data['errors'][0]['error_code'], code)
            self.assertEqual(res.data['errors'][0]['field_name'], 'email')
        self.assertEqual(OwnerGoogleEmail.objects.count(), 1)
        self.assertFalse(AuditLog.objects.filter(action=audit.OWNER_EMAIL_ADDED).exists())

    def test_add_that_loses_a_race_is_a_duplicate_not_a_crash(self):
        self.as_owner()
        # as if another owner's add landed between this request's check and its save
        with mock.patch.object(OwnerGoogleEmailSerializer, 'validate_email', lambda self, value: value.strip().lower()):
            res = self.client.post(EMAILS, {'email': BOSS}, format='json')
        self.assertEqual(res.status_code, 400)
        self.assertEqual((res.data['errors'][0]['error_code'], res.data['errors'][0]['field_name']), ('DUPLICATE', 'email'))
        self.assertEqual(OwnerGoogleEmail.objects.count(), 1)
        self.assertFalse(AuditLog.objects.filter(action=audit.OWNER_EMAIL_ADDED).exists())

    def test_only_owners_may_see_or_change_the_list(self):
        self.as_owner()
        self.client.get(EMAILS)
        entry = self.entry(BOSS)
        admin = self.make_user(email='admin@example.com', roles=[(self.admin, None)])  # every admin permission
        everything = make_role('Everything', ADMIN_CODES + ['reports.view', 'orders.view'])
        manager = self.make_user(email='manager@example.com', roles=[(everything, None), (self.manager, self.dxb)])
        cashier = self.make_user(email='cashier@example.com', roles=[(self.cashier, self.dxb)])

        for user, status in ((admin, 403), (manager, 403), (cashier, 403), (None, 401)):
            self.client.force_authenticate(user)
            self.assertEqual(self.client.get(EMAILS).status_code, status)
            self.assertEqual(self.client.post(EMAILS, {'email': 'me@example.com'}, format='json').status_code, status)
            self.assertEqual(self.client.delete(f'{EMAILS}{entry.id}/').status_code, status)
        self.assertEqual(list(OwnerGoogleEmail.objects.values_list('email', flat=True)), [BOSS])
        self.assertEqual(actions(), [audit.OWNER_EMAIL_SEEDED])

    def test_removing_an_email_locks_its_google_account_out_at_once(self):
        account, their_client = self.google_owner()
        self.assertEqual(their_client.get('/api/auth/me/').status_code, 200)

        self.as_owner()
        res = self.client.delete(f'{EMAILS}{self.entry(BOSS).id}/')
        self.assertEqual(res.status_code, 200)
        self.assertFalse(OwnerGoogleEmail.objects.filter(email=BOSS).exists())
        row = AuditLog.objects.get(action=audit.OWNER_EMAIL_REMOVED)
        self.assertEqual((row.actor, row.target), (self.owner, BOSS))

        account.refresh_from_db()
        self.assertFalse(account.is_active)
        self.assertEqual(their_client.get('/api/auth/me/').status_code, 401)        # old access token
        self.assertEqual(their_client.post('/api/auth/refresh/').status_code, 401)  # old refresh token
        # and a new Google sign-in is refused
        sent = {k: v[0] for k, v in parse_qs(urlparse(their_client.get(START)['Location']).query).items()}
        with mock.patch('accounts.google.exchange_code', return_value='raw-id-token'), \
                mock.patch('accounts.google.verify_id_token', return_value=claims_for()):
            again = their_client.get(CALLBACK, {'code': 'c', 'state': sent['state']})
        self.assertEqual(again['Location'], '/login?google=not_allowed')

    def test_deleting_the_user_takes_the_email_off_the_list_and_the_same_google_account_stays_out(self):
        account, their_client = self.google_owner()
        self.as_owner()
        self.assertEqual(self.client.delete(f'/api/users/{account.pk}/').status_code, 200)
        self.assertFalse(User.objects.filter(pk=account.pk).exists())
        self.assertFalse(OwnerGoogleEmail.objects.filter(email=BOSS).exists())  # entry and its Google id are gone
        removed = AuditLog.objects.get(action=audit.OWNER_EMAIL_REMOVED)
        self.assertEqual((removed.actor, removed.target), (self.owner, BOSS))
        self.assertEqual(their_client.get('/api/auth/me/').status_code, 401)

        again = self.google_sign_in(APIClient())  # the same Google account tries again
        self.assertEqual(again['Location'], '/login?google=not_allowed')
        self.assertNotIn(ACCESS, again.cookies)
        self.assertFalse(User.objects.filter(email=BOSS).exists())  # no fresh owner was made
        refused = AuditLog.objects.get(action=audit.OWNER_SIGN_IN_REFUSED)
        self.assertEqual(refused.target, BOSS)

    def _lost_race(self, winner_is_owner):
        """The first Google sign-in loses the race to the Users page: its lookup saw no account, then the
        insert hits the unique email of the account that appeared in between (a real IntegrityError)."""
        from roles.models import Permission, Role, RolePermission
        from roles.seed import ensure_owner_role
        winner = User.objects.create_user(email=BOSS, password=PASSWORD, full_name='Made on the Users page')
        if winner_is_owner:
            UserRole.objects.create(user=winner, role=ensure_owner_role(Role, RolePermission, Permission), branch=None)
        with mock.patch('accounts.owner_access._user_of', return_value=None):
            return self.google_sign_in(APIClient())

    def test_a_first_sign_in_that_loses_the_race_to_an_owner_account_uses_that_account(self):
        res = self._lost_race(winner_is_owner=True)
        self.assertEqual(res['Location'], '/')
        self.assertEqual(User.objects.filter(email=BOSS).count(), 1)
        self.assertEqual(self.entry(BOSS).user, User.objects.get(email=BOSS))
        self.assertEqual(AuditLog.objects.filter(action=audit.OWNER_ACCOUNT_CREATED).count(), 0)

    def test_a_first_sign_in_that_loses_the_race_to_a_staff_account_is_refused_and_audited(self):
        res = self._lost_race(winner_is_owner=False)
        self.assertEqual(res['Location'], '/login?google=account')
        self.assertNotIn(ACCESS, res.cookies)
        self.assertEqual(self.entry(BOSS).google_sub, '')  # nothing was enrolled
        self.assertEqual(AuditLog.objects.filter(action=audit.OWNER_SIGN_IN_REFUSED, target=BOSS).count(), 1)

    def test_deleting_a_staff_account_that_took_an_owners_old_email_leaves_the_owners_entry(self):
        account, their_client = self.google_owner()
        User.objects.filter(pk=account.pk).update(email='renamed@example.com')  # the owner's email changed ...
        staff = User.objects.create_user(email=BOSS, password=PASSWORD, full_name='Staff')  # ... a staff account took it
        self.as_owner()
        self.assertEqual(self.client.delete(f'/api/users/{staff.pk}/').status_code, 200)
        entry = self.entry(BOSS)  # still there, still tied to the owner and their Google account
        self.assertEqual((entry.user_id, entry.google_sub), (account.pk, 'google-id-1'))
        self.assertFalse(AuditLog.objects.filter(action=audit.OWNER_EMAIL_REMOVED).exists())
        self.assertEqual(their_client.get('/api/auth/me/').status_code, 200)

    def test_a_google_only_owner_cannot_be_switched_on_without_a_listed_address(self):
        account, _ = self.google_owner()
        self.as_owner()
        self.client.delete(f'{EMAILS}{self.entry(BOSS).id}/')  # switches the account off
        res = self.client.patch(f'/api/users/{account.id}/', {'is_active': True}, format='json')
        self.assertEqual(res.status_code, 400)
        account.refresh_from_db()
        self.assertFalse(account.is_active)
        self.add(BOSS)  # the address is listed again: now an owner may switch them on
        res = self.client.patch(f'/api/users/{account.id}/', {'is_active': True}, format='json')
        self.assertEqual(res.status_code, 200)
        account.refresh_from_db()
        self.assertTrue(account.is_active)

    def test_last_owner_check_does_not_count_a_google_owner_with_no_listed_address(self):
        account, _ = self.google_owner()
        OwnerGoogleEmail.objects.filter(email=BOSS).delete()  # active, but nothing lets them in any more
        self.as_owner()
        url = f'/api/users/{self.owner.id}/'
        self.assertEqual(self.client.patch(url, {'is_active': False}, format='json').status_code, 400)
        self.assertEqual(self.client.delete(f'/api/users/{account.id}/').status_code, 200)  # not the last real owner
        self.assertEqual(self.client.patch(url, {'is_active': False}, format='json').status_code, 400)

    def test_last_owner_check_counts_a_listed_google_owner_and_a_legacy_password_owner(self):
        account, _ = self.google_owner()  # active, listed
        self.as_owner()
        url = f'/api/users/{self.owner.id}/'
        self.assertEqual(self.client.patch(url, {'is_active': False}, format='json').status_code, 200)
        User.objects.filter(pk=self.owner.pk).update(is_active=True)
        OwnerGoogleEmail.objects.filter(email=BOSS).delete()
        self.assertEqual(self.client.patch(url, {'is_active': False}, format='json').status_code, 400)
        legacy = User.objects.create_user(email='partner@example.com', password=PASSWORD, full_name='Partner')
        UserRole.objects.create(user=legacy, role=self.owner_role)
        self.assertEqual(self.client.patch(url, {'is_active': False}, format='json').status_code, 200)

    def test_adding_the_email_back_does_not_switch_the_account_on(self):
        account, their_client = self.google_owner()
        self.as_owner()
        self.client.delete(f'{EMAILS}{self.entry(BOSS).id}/')
        res = self.client.post(EMAILS, {'email': BOSS}, format='json')
        self.assertEqual(res.status_code, 201)
        self.assertTrue(body(res)['account_off'])
        self.assertEqual([(row['email'], row['account_off']) for row in body(self.client.get(EMAILS))], [(BOSS, True)])
        account.refresh_from_db()
        self.assertFalse(account.is_active)
        self.assertEqual(their_client.get('/api/auth/me/').status_code, 401)  # the old access token stays dead
        self.assertEqual(self.google_sign_in(APIClient())['Location'], '/login?google=account')

        # an owner switches the account on (Users page); only then does Google let them in again
        self.assertEqual(self.client.patch(f'/api/users/{account.id}/', {'is_active': True}, format='json').status_code, 200)
        self.assertEqual(their_client.get('/api/auth/me/').status_code, 401)        # the token from before stays dead
        self.assertEqual(their_client.post('/api/auth/refresh/').status_code, 401)
        self.assertEqual(self.google_sign_in(APIClient())['Location'], '/')
        self.assertFalse(body(self.client.get(EMAILS))[0]['account_off'])

    def test_removal_follows_the_account_after_its_email_was_changed(self):
        account, their_client = self.google_owner()
        self.as_owner()
        renamed = self.client.patch(f'/api/users/{account.id}/', {'email': 'renamed@example.com'}, format='json')
        self.assertEqual(renamed.status_code, 200)
        # the same person still comes in through the listed Google address, as the same account
        again = APIClient()
        self.assertEqual(self.google_sign_in(again)['Location'], '/')
        self.assertEqual(body(again.get('/api/auth/me/'))['id'], str(account.id))
        self.assertFalse(User.objects.filter(email=BOSS).exists())
        self.assertEqual(their_client.get('/api/auth/me/').status_code, 200)

        self.assertEqual(self.client.delete(f'{EMAILS}{self.entry(BOSS).id}/').status_code, 200)
        account.refresh_from_db()
        self.assertFalse(account.is_active)
        for client in (their_client, again):
            self.assertEqual(client.get('/api/auth/me/').status_code, 401)
            self.assertEqual(client.post('/api/auth/refresh/').status_code, 401)

    def test_owner_whose_email_was_changed_still_cannot_remove_their_own_entry(self):
        account, client = self.google_owner()
        User.objects.filter(pk=account.pk).update(email='renamed@example.com')
        rows = body(client.get(EMAILS))
        self.assertEqual([(row['email'], row['is_you']) for row in rows], [(BOSS, True)])
        self.assertEqual(client.delete(f'{EMAILS}{rows[0]["id"]}/').status_code, 400)
        self.assertTrue(OwnerGoogleEmail.objects.filter(email=BOSS).exists())

    def test_removing_and_adding_again_lets_a_new_google_account_take_the_email(self):
        account, _ = self.google_owner()  # ties the entry to google-id-1
        self.assertTrue(body(self.client_as_owner().get(EMAILS))[0]['enrolled'])
        self.client.delete(f'{EMAILS}{self.entry(BOSS).id}/')
        self.assertFalse(self.add(BOSS)['enrolled'])  # a fresh entry, tied to nobody
        self.client.patch(f'/api/users/{account.id}/', {'is_active': True}, format='json')

        self.assertEqual(self.google_sign_in(APIClient(), sub='google-id-2')['Location'], '/')
        self.assertEqual(self.entry(BOSS).google_sub, 'google-id-2')
        self.assertEqual(self.google_sign_in(APIClient(), sub='google-id-1')['Location'], '/login?google=other_google')

    def test_account_switched_off_on_the_users_page_stays_off_when_its_email_is_added(self):
        self.add('partner@example.com')
        account, _ = self.google_owner('partner@example.com')
        self.client.patch(f'/api/users/{account.id}/', {'is_active': False}, format='json')  # nothing to do with the list
        self.client.delete(f'{EMAILS}{self.entry(account.email).id}/')
        self.add(account.email)
        account.refresh_from_db()
        self.assertFalse(account.is_active)

    def test_removing_a_password_owners_email_ends_sessions_but_keeps_the_account(self):
        second = User.objects.create_user(email='partner@example.com', password=PASSWORD, full_name='Partner')
        UserRole.objects.create(user=second, role=self.owner_role)
        self.add(second.email)
        _, their_client = self.google_owner(second.email)
        self.assertEqual(self.client.delete(f'{EMAILS}{self.entry(second.email).id}/').status_code, 200)
        second.refresh_from_db()
        self.assertTrue(second.is_active)  # still has the password login
        self.assertEqual(their_client.get('/api/auth/me/').status_code, 401)        # the Google session: access token
        self.assertEqual(their_client.post('/api/auth/refresh/').status_code, 401)  # ... and refresh token

    def test_removing_renaming_and_adding_again_does_not_make_a_second_owner(self):
        account, their_client = self.google_owner()
        self.as_owner()
        self.client.patch(f'/api/users/{account.id}/', {'email': 'renamed@example.com'}, format='json')
        self.assertEqual(self.client.delete(f'{EMAILS}{self.entry(BOSS).id}/').status_code, 200)
        account.refresh_from_db()
        self.assertFalse(account.is_active)
        res = self.add(BOSS)  # a fresh entry, tied to no Google account
        self.assertEqual((res['enrolled'], res['account_off']), (False, True))
        self.assertEqual([(row['email'], row['account_off']) for row in body(self.client.get(EMAILS))], [(BOSS, True)])

        # the original user is found again: still switched off, so refused; no new owner is made
        self.assertEqual(self.google_sign_in(APIClient())['Location'], '/login?google=account')
        self.assertFalse(User.objects.filter(email=BOSS).exists())
        self.assertEqual(UserRole.objects.filter(role=self.owner_role).count(), 2)  # the first owner and this one

        # an owner switches it on: the same user comes in, and the entry is tied to them again
        self.client.patch(f'/api/users/{account.id}/', {'is_active': True}, format='json')
        again = APIClient()
        self.assertEqual(self.google_sign_in(again)['Location'], '/')
        self.assertEqual(body(again.get('/api/auth/me/'))['id'], str(account.id))
        self.assertEqual(self.entry(BOSS).user_id, account.id)
        self.assertEqual(their_client.get('/api/auth/me/').status_code, 401)  # the old tokens stay dead

    def test_an_owner_listed_under_two_addresses_is_still_found_after_either_is_removed_and_added(self):
        account, _ = self.google_owner()  # listed and signed in as BOSS
        self.as_owner()
        self.client.patch(f'/api/users/{account.id}/', {'email': 'renamed@example.com'}, format='json')
        self.add('renamed@example.com')
        self.assertEqual(self.google_sign_in(APIClient(), 'renamed@example.com')['Location'], '/')  # same user, 2nd address
        self.assertEqual(OwnerEmailLink.objects.filter(user=account).count(), 2)

        self.assertEqual(self.client.delete(f'{EMAILS}{self.entry(BOSS).id}/').status_code, 200)
        account.refresh_from_db()
        self.assertFalse(account.is_active)
        res = self.add(BOSS)  # the first address comes back
        self.assertTrue(res['account_off'])
        self.assertEqual({row['email']: row['account_off'] for row in body(self.client.get(EMAILS))},
                         {BOSS: True, 'renamed@example.com': True})
        self.assertEqual(self.google_sign_in(APIClient())['Location'], '/login?google=account')
        self.assertFalse(User.objects.filter(email=BOSS).exists())  # no second owner was made

    def test_a_google_created_owner_is_google_only_and_cannot_get_a_password(self):
        account, their_client = self.google_owner()
        self.assertTrue(account.google_only)
        self.assertEqual(OwnerEmailLink.objects.get(email=BOSS).user_id, account.id)
        self.assertFalse(account.has_usable_password())
        self.as_owner()
        # the Users page cannot set one
        res = self.client.patch(f'/api/users/{account.id}/', {'password': 'Another-Str0ng-pass-987'}, format='json')
        self.assertEqual(res.status_code, 400)
        account.refresh_from_db()
        self.assertFalse(account.has_usable_password())
        # the owner's own "change password" cannot either
        res = their_client.post('/api/auth/change-password/',
                                {'current_password': 'whatever-1', 'new_password': 'Another-Str0ng-pass-987'}, format='json')
        self.assertEqual(res.status_code, 400)
        account.refresh_from_db()
        self.assertFalse(account.has_usable_password())

    def test_password_login_is_refused_for_a_google_only_owner_even_if_a_password_exists(self):
        account, _ = self.google_owner()
        account.set_password(PASSWORD)  # as if set from the database shell
        account.save(update_fields=['password'])
        res = APIClient().post('/api/auth/login/', {'email': BOSS, 'password': PASSWORD}, format='json')
        self.assertEqual(res.status_code, 400)
        self.assertNotIn(ACCESS, res.cookies)

    def test_an_owner_who_had_a_password_before_google_keeps_the_password_login(self):
        second = User.objects.create_user(email='partner@example.com', password=PASSWORD, full_name='Partner')
        UserRole.objects.create(user=second, role=self.owner_role)
        self.add(second.email)
        self.google_owner(second.email)
        second.refresh_from_db()
        self.assertFalse(second.google_only)  # the legacy exception: not made Google-only by signing in
        self.assertEqual(APIClient().post('/api/auth/login/', {'email': second.email, 'password': PASSWORD},
                                          format='json').status_code, 200)
        new_password = 'Another-Str0ng-pass-987'
        res = self.client.patch(f'/api/users/{second.id}/', {'password': new_password}, format='json')
        self.assertEqual(res.status_code, 200)
        self.assertEqual(APIClient().post('/api/auth/login/', {'email': second.email, 'password': new_password},
                                          format='json').status_code, 200)

    def test_listing_then_removing_a_staff_email_leaves_the_staff_account_alone(self):
        staff = self.make_user(email='cashier@example.com', roles=[(self.cashier, self.dxb)])
        staff_client = APIClient()
        staff_client.post('/api/auth/login/', {'email': staff.email, 'password': PASSWORD}, format='json')
        self.add(staff.email)  # a mistake: this address could never sign in with Google
        self.assertEqual(self.client.delete(f'{EMAILS}{self.entry(staff.email).id}/').status_code, 200)
        staff.refresh_from_db()
        self.assertTrue(staff.is_active)
        self.assertEqual(staff_client.post('/api/auth/refresh/').status_code, 200)  # still logged in

    def test_adding_an_email_never_switches_on_a_staff_account(self):
        staff = self.make_user(email='old-staff@example.com', roles=[(self.cashier, self.dxb)])
        User.objects.filter(pk=staff.pk).update(is_active=False)
        self.add(staff.email)
        staff.refresh_from_db()
        self.assertFalse(staff.is_active)

    @override_settings(OWNER_GOOGLE_EMAILS=[])
    def test_a_list_started_by_hand_is_not_filled_from_the_settings_later(self):
        self.add('salman@example.com')
        with override_settings(OWNER_GOOGLE_EMAILS=[BOSS]):
            self.assertEqual([row['email'] for row in body(self.client.get(EMAILS))], ['salman@example.com'])
            self.assertEqual(self.google_sign_in(APIClient())['Location'], '/login?google=not_allowed')
        self.assertFalse(AuditLog.objects.filter(action=audit.OWNER_EMAIL_SEEDED).exists())

    def test_owner_cannot_remove_the_account_they_are_signed_in_with(self):
        account, client = self.google_owner()
        rows = body(client.get(EMAILS))
        self.assertEqual([(row['email'], row['is_you']) for row in rows], [(BOSS, True)])
        res = client.delete(f'{EMAILS}{rows[0]["id"]}/')
        self.assertEqual(res.status_code, 400)
        self.assertEqual(res.data['errors'][0]['error_code'], 'OPERATION_NOT_ALLOWED')
        self.assertTrue(OwnerGoogleEmail.objects.filter(email=BOSS).exists())
        account.refresh_from_db()
        self.assertTrue(account.is_active)
