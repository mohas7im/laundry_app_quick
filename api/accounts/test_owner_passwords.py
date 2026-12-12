"""The owner sets or resets a user's password (Users & passwords page)."""
from rest_framework.test import APIClient

from roles.models import UserRole
from . import audit
from .models import AuditLog, User
from .test_management import ADMIN_CODES, PASSWORD, Base, make_role
from .tests import REFRESH, body, error_fields

NEW_PASSWORD = 'Fresh-start-2468'


def url(user):
    return f'/api/owner/users/{user.id}/set-password/'


class OwnerSetPasswordTests(Base):
    def setUp(self):
        super().setUp()
        self.staff = self.make_user(email='cashier@example.com', roles=[(self.cashier, self.dxb)])

    def login(self, email, password):
        client = APIClient()
        return client, client.post('/api/auth/login/', {'email': email, 'password': password}, format='json')

    def set_password(self, target, password=NEW_PASSWORD):
        return self.client.post(url(target), {'new_password': password}, format='json')

    def assert_unchanged(self, user):
        user.refresh_from_db()
        self.assertTrue(user.check_password(PASSWORD))
        self.assertFalse(AuditLog.objects.filter(action=audit.USER_PASSWORD_SET).exists())

    def test_owner_resets_a_staff_password(self):
        self.as_owner()
        res = self.set_password(self.staff)
        self.assertEqual(res.status_code, 200)
        self.assertIsNone(body(res))
        self.assertNotIn(NEW_PASSWORD, str(res.data))  # never sent back

        self.staff.refresh_from_db()
        self.assertTrue(self.staff.check_password(NEW_PASSWORD))
        self.assertNotIn(NEW_PASSWORD, self.staff.password)  # stored hashed
        self.assertEqual(self.login(self.staff.email, NEW_PASSWORD)[1].status_code, 200)
        self.assertEqual(self.login(self.staff.email, PASSWORD)[1].status_code, 400)

    def test_reset_is_logged_without_the_password(self):
        self.as_owner()
        self.set_password(self.staff)
        row = AuditLog.objects.get(action=audit.USER_PASSWORD_SET)
        self.assertEqual((row.actor, row.actor_email, row.target), (self.owner, self.owner.email, self.staff.email))
        self.assertIsNotNone(row.created_at)
        for value in (row.target, row.detail, row.actor_email, row.action):
            self.assertNotIn(NEW_PASSWORD, value)

    def test_reset_ends_the_users_sessions(self):
        staff_client, logged_in = self.login(self.staff.email, PASSWORD)
        self.assertEqual(logged_in.status_code, 200)
        old_refresh = staff_client.cookies[REFRESH].value

        self.as_owner()
        self.assertEqual(self.set_password(self.staff).status_code, 200)

        self.assertEqual(staff_client.get('/api/auth/me/').status_code, 401)        # the old access token is dead at once
        self.assertEqual(staff_client.post('/api/auth/refresh/').status_code, 401)  # the old refresh token is dead
        reuse = APIClient()
        reuse.cookies[REFRESH] = old_refresh
        self.assertEqual(reuse.post('/api/auth/refresh/').status_code, 401)

    def test_owner_can_reset_any_role_and_a_switched_off_user(self):
        supervisor = self.make_user(email='supervisor@example.com', roles=[(self.manager, self.dxb)])
        admin = self.make_user(email='admin@example.com', roles=[(self.admin, None)])
        off = self.make_user(email='driver@example.com', roles=[(self.cashier, self.shj)])
        User.objects.filter(pk=off.pk).update(is_active=False)
        self.as_owner()
        for user in (supervisor, admin, off):
            self.assertEqual(self.set_password(user).status_code, 200)
            user.refresh_from_db()
            self.assertTrue(user.check_password(NEW_PASSWORD))
        self.assertFalse(User.objects.get(pk=off.pk).is_active)  # a reset does not switch anyone on
        self.assertEqual(AuditLog.objects.filter(action=audit.USER_PASSWORD_SET).count(), 3)

    def test_only_the_owner_may_reset(self):
        admin = self.make_user(email='admin@example.com', roles=[(self.admin, None)])  # has users.edit
        everything = make_role('Everything', ADMIN_CODES + ['reports.view', 'orders.view'])
        manager = self.make_user(email='manager@example.com', roles=[(everything, None), (self.manager, self.dxb)])
        for user, status in ((admin, 403), (manager, 403), (self.staff, 403), (None, 401)):
            self.client.force_authenticate(user)
            self.assertEqual(self.set_password(self.staff).status_code, status)
            self.assertEqual(self.set_password(self.owner).status_code, status)
        self.assert_unchanged(self.staff)
        self.assert_unchanged(self.owner)

    def test_password_rules_apply(self):
        self.as_owner()
        weak = ['short1A', '12345678901', 'password123', self.staff.email, '']
        for password in weak:
            with self.subTest(password=password):
                res = self.set_password(self.staff, password)
                self.assertEqual(res.status_code, 400)
                self.assertEqual(error_fields(res), {'new_password'})
                self.assertNotIn(password or 'no-password', str(res.data['errors']))
        self.assertEqual(self.client.post(url(self.staff), {}, format='json').status_code, 400)
        self.assert_unchanged(self.staff)

    def test_unknown_user(self):
        self.as_owner()
        res = self.client.post('/api/owner/users/00000000-0000-4000-8000-000000000000/set-password/',
                               {'new_password': NEW_PASSWORD}, format='json')
        self.assertEqual(res.status_code, 404)

    def test_google_only_owner_gets_no_password(self):
        google_owner = User.objects.create_user(
            email='boss@example.com', password=None, full_name='The Boss', google_only=True)
        UserRole.objects.create(user=google_owner, role=self.owner_role)
        self.as_owner()
        res = self.set_password(google_owner)
        self.assertEqual(res.status_code, 400)
        self.assertEqual(res.data['errors'][0]['error_code'], 'OPERATION_NOT_ALLOWED')
        # the Users form refuses it too
        form = self.client.patch(f'/api/users/{google_owner.id}/', {'password': NEW_PASSWORD}, format='json')
        self.assertEqual(form.status_code, 400)
        self.assertEqual(error_fields(form), {'password'})
        google_owner.refresh_from_db()
        self.assertFalse(google_owner.has_usable_password())
        self.assertFalse(AuditLog.objects.filter(action=audit.USER_PASSWORD_SET).exists())

    def test_owner_resetting_their_own_password_stays_logged_in_here_only(self):
        here, _ = self.login(self.owner.email, PASSWORD)
        elsewhere, _ = self.login(self.owner.email, PASSWORD)
        res = here.post(url(self.owner), {'new_password': NEW_PASSWORD}, format='json')
        self.assertEqual(res.status_code, 200)
        self.assertEqual(here.get('/api/auth/me/').status_code, 200)             # this device got a new pair
        self.assertEqual(here.post('/api/auth/refresh/').status_code, 200)
        self.assertEqual(elsewhere.get('/api/auth/me/').status_code, 401)        # every other device is out, now
        self.assertEqual(elsewhere.post('/api/auth/refresh/').status_code, 401)

    def test_users_list_says_who_has_no_password(self):
        google_owner = User.objects.create_user(email='boss@example.com', password=None, full_name='The Boss')
        UserRole.objects.create(user=google_owner, role=self.owner_role)
        self.as_owner()
        rows = {row['email']: row['has_password'] for row in body(self.client.get('/api/users/'))}
        self.assertEqual((rows['boss@example.com'], rows[self.staff.email]), (False, True))

    def test_password_set_on_the_users_form_is_logged_too(self):
        self.as_owner()
        res = self.client.patch(f'/api/users/{self.staff.id}/', {'password': NEW_PASSWORD}, format='json')
        self.assertEqual(res.status_code, 200)
        row = AuditLog.objects.get(action=audit.USER_PASSWORD_SET)
        self.assertEqual((row.actor, row.target), (self.owner, self.staff.email))
        self.assertNotIn(NEW_PASSWORD, row.detail)
        self.client.patch(f'/api/users/{self.staff.id}/', {'phone': '050 000 0000'}, format='json')  # no password
        self.assertEqual(AuditLog.objects.filter(action=audit.USER_PASSWORD_SET).count(), 1)
