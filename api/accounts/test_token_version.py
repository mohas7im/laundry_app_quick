"""
Ending a user's sessions works at once: every token carries the user's token version ("tv")
and is refused as soon as the user's version has moved on, not only when it expires.
"""
from rest_framework.test import APIClient
from rest_framework_simplejwt.tokens import AccessToken

from .models import User
from .serializers import StaffUserSerializer
from .test_management import PASSWORD, Base
from .tests import ACCESS, REFRESH
from .tokens import build_tokens, revoke_all_sessions

ME = '/api/auth/me/'
REFRESH_URL = '/api/auth/refresh/'


class TokenVersionTests(Base):
    def setUp(self):
        super().setUp()
        self.staff = self.make_user(email='cashier@example.com', roles=[(self.cashier, self.dxb)])

    def logged_in(self, user=None):
        client = APIClient()
        res = client.post('/api/auth/login/', {'email': (user or self.staff).email, 'password': PASSWORD}, format='json')
        self.assertEqual(res.status_code, 200)
        return client

    def assert_logged_out(self, client):
        """The tokens this client holds are refused (each tried from a clean client, so nothing is cleared)."""
        with_access, with_refresh = APIClient(), APIClient()
        with_access.cookies[ACCESS] = client.cookies[ACCESS].value
        with_refresh.cookies[REFRESH] = client.cookies[REFRESH].value
        self.assertEqual(with_access.get(ME).status_code, 401)             # the access token it already holds
        self.assertEqual(with_refresh.post(REFRESH_URL).status_code, 401)  # and no new one

    def test_tokens_carry_the_users_version(self):
        refresh, access, _, _ = build_tokens(self.staff)
        self.assertEqual((refresh['tv'], access['tv']), (0, 0))
        revoke_all_sessions(self.staff)
        self.assertEqual(self.staff.token_version, 1)  # updated in place: tokens built next are valid
        self.assertEqual(build_tokens(self.staff)[1]['tv'], 1)

    def test_revoking_ends_access_and_refresh_tokens_at_once(self):
        client = self.logged_in()
        self.assertEqual(client.get(ME).status_code, 200)
        revoke_all_sessions(User.objects.get(pk=self.staff.pk))
        self.assert_logged_out(client)
        self.assertEqual(self.logged_in().get(ME).status_code, 200)  # a new login works

    def test_access_token_in_a_header_is_checked_too(self):
        access = str(build_tokens(self.staff)[1])
        client = APIClient()
        client.credentials(HTTP_AUTHORIZATION=f'Bearer {access}')
        self.assertEqual(client.get(ME).status_code, 200)
        revoke_all_sessions(self.staff)
        self.assertEqual(client.get(ME).status_code, 401)

    def test_a_refresh_token_of_an_older_version_is_refused_even_if_not_blacklisted(self):
        client = self.logged_in()
        User.objects.filter(pk=self.staff.pk).update(token_version=5)  # version moved, blacklist untouched
        self.assertEqual(client.post(REFRESH_URL).status_code, 401)

    def test_token_from_before_this_check_still_works_until_sessions_are_ended(self):
        old_style = AccessToken.for_user(self.staff)  # no "tv" claim, as issued before this change
        self.assertNotIn('tv', old_style)
        client = APIClient()
        client.cookies[ACCESS] = str(old_style)
        self.assertEqual(client.get(ME).status_code, 200)  # nobody is logged out by the update itself
        revoke_all_sessions(self.staff)
        self.assertEqual(client.get(ME).status_code, 401)

    def test_switching_a_user_off_and_on_again_keeps_the_old_tokens_dead(self):
        client = self.logged_in()
        self.as_owner()
        for is_active in (False, True):
            res = self.client.patch(f'/api/users/{self.staff.id}/', {'is_active': is_active}, format='json')
            self.assertEqual(res.status_code, 200)
            self.assert_logged_out(client)

    def test_password_set_on_the_users_form_ends_the_users_access_token_at_once(self):
        client = self.logged_in()
        self.as_owner()
        res = self.client.patch(f'/api/users/{self.staff.id}/', {'password': 'Fresh-start-2468'}, format='json')
        self.assertEqual(res.status_code, 200)
        self.assert_logged_out(client)

    def test_changing_your_own_password_keeps_this_device_and_ends_the_others(self):
        here, elsewhere = self.logged_in(), self.logged_in()
        res = here.post('/api/auth/change-password/',
                        {'current_password': PASSWORD, 'new_password': 'Fresh-start-2468'}, format='json')
        self.assertEqual(res.status_code, 200)
        self.assertEqual(here.get(ME).status_code, 200)
        self.assertEqual(here.post(REFRESH_URL).status_code, 200)
        self.assert_logged_out(elsewhere)

    def test_user_edit_loaded_before_the_sessions_were_ended_does_not_bring_them_back(self):
        client = self.logged_in()
        stale = User.objects.get(pk=self.staff.pk)                # the Users form has loaded the user ...
        revoke_all_sessions(User.objects.get(pk=self.staff.pk))   # ... another request ends the sessions ...
        StaffUserSerializer().update(stale, {'phone': '050 000 0000', 'is_active': True})  # ... the form saves
        saved = User.objects.get(pk=self.staff.pk)
        self.assertEqual((saved.phone, saved.token_version), ('050 000 0000', 1))
        self.assert_logged_out(client)

    def test_editing_a_user_does_not_change_the_token_version(self):
        client = self.logged_in()
        self.as_owner()
        res = self.client.patch(f'/api/users/{self.staff.id}/', {'phone': '050 000 0000', 'pin': '4321'}, format='json')
        self.assertEqual(res.status_code, 200)
        saved = User.objects.get(pk=self.staff.pk)
        self.assertEqual((saved.phone, bool(saved.pin_hash), saved.token_version), ('050 000 0000', True, 0))
        self.assertEqual(client.get(ME).status_code, 200)  # an ordinary edit logs nobody out

    def test_another_users_sessions_are_not_touched(self):
        other = self.make_user(email='driver@example.com', roles=[(self.cashier, self.shj)])
        client = self.logged_in(other)
        revoke_all_sessions(self.staff)
        self.assertEqual(client.get(ME).status_code, 200)
        self.assertIn(REFRESH, client.cookies)
