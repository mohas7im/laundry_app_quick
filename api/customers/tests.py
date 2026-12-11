import uuid
from decimal import Decimal
from types import SimpleNamespace
from unittest import mock

from django.db import connection
from rest_framework.exceptions import PermissionDenied

from accounts.test_management import PASSWORD, Base, make_role
from accounts.tests import body, error_fields
from roles.models import UserRole
from .models import Customer
from .serializers import CustomerSerializer

ALL = ['customers.view', 'customers.create', 'customers.edit', 'customers.delete']


class CustomerApiTests(Base):
    """Customers are counter work: permissions come from the ACTIVE branch (access token)."""

    def setUp(self):
        super().setUp()
        self.counter = make_role('Counter', ALL)

    def login(self, user_email, branch=None):
        """Real login, so the access-token cookie carries the branch's permissions."""
        res = self.client.post('/api/auth/login/', {'email': user_email, 'password': PASSWORD,
                                                   'branch_id': str(branch.id) if branch else None}, format='json')
        self.assertEqual(res.status_code, 200, res.data)

    def staff(self, roles):
        self.make_user('cashier@shop.com', roles=roles)
        return 'cashier@shop.com'

    def test_branch_role_can_manage_customers_in_its_branch(self):
        self.login(self.staff([(self.counter, self.dxb)]), self.dxb)
        res = self.client.post('/api/customers/', {'name': ' Fatima ', 'phone': '+971 50-123 4567',
                                                   'notes': 'No starch'}, format='json')
        self.assertEqual(res.status_code, 201, res.data)
        self.assertEqual(res.data['message'], 'Customer created successfully.')
        created = body(res)
        self.assertEqual(created['name'], 'Fatima')
        self.assertEqual(created['phone'], '+971501234567')        # stored normalised
        self.assertEqual(created['branch'], self.dxb.id)          # registered at the active branch
        self.assertEqual(created['branch_name'], 'Dubai Marina')

        self.assertEqual([c['name'] for c in body(self.client.get('/api/customers/'))], ['Fatima'])
        url = f"/api/customers/{created['id']}/"
        self.assertEqual(self.client.patch(url, {'email': 'F@Mail.com'}, format='json').status_code, 200)
        self.assertEqual(Customer.objects.get().email, 'f@mail.com')
        self.assertEqual(self.client.delete(url).status_code, 200)
        self.assertFalse(Customer.objects.exists())

    def test_permission_only_in_the_branch_it_was_given(self):
        viewer = make_role('Viewer', ['customers.view'])
        email = self.staff([(self.counter, self.dxb), (viewer, self.shj)])

        self.login(email, self.shj)  # only customers.view here
        self.assertEqual(self.client.get('/api/customers/').status_code, 200)
        res = self.client.post('/api/customers/', {'name': 'A', 'phone': '0501234567'}, format='json')
        self.assertEqual(res.status_code, 403)
        self.assertEqual(res.data['errors'][0]['error_code'], 'PERMISSION_DENIED')

        self.login(email, self.dxb)
        res = self.client.post('/api/customers/', {'name': 'A', 'phone': '0501234567'}, format='json')
        self.assertEqual(res.status_code, 201)

    def test_no_customer_permission(self):
        self.login(self.staff([(self.cashier, self.dxb)]), self.dxb)  # orders only
        self.assertEqual(self.client.get('/api/customers/').status_code, 403)

    def test_one_list_for_every_branch(self):
        Customer.objects.create(name='Ali', phone='+971500000001', branch=self.shj)
        self.login(self.staff([(self.counter, self.dxb)]), self.dxb)
        self.assertEqual([c['name'] for c in body(self.client.get('/api/customers/'))], ['Ali'])

    def test_validation(self):
        Customer.objects.create(name='Ali', phone='+971500000001', branch=self.dxb)
        self.login(self.staff([(self.counter, self.dxb)]), self.dxb)
        post = lambda **kw: self.client.post('/api/customers/', kw, format='json')  # noqa: E731

        res = post()
        self.assertEqual(error_fields(res), {'name', 'phone'})
        self.assertEqual({e['error_code'] for e in res.data['errors']}, {'REQUIRED'})

        res = post(name='B', phone='+971 50 000 0001')  # same number, other spacing
        self.assertEqual(res.data['errors'][0]['error_code'], 'DUPLICATE')
        self.assertEqual(error_fields(res), {'phone'})

        self.assertEqual(error_fields(post(name='B', phone='12ab')), {'phone'})
        self.assertEqual(error_fields(post(name='B', phone='123')), {'phone'})          # too short
        self.assertEqual(error_fields(post(name='B', phone='0509999999', email='x')), {'email'})

    def test_customer_type(self):
        self.login(self.staff([(self.counter, self.dxb)]), self.dxb)
        created = body(self.client.post('/api/customers/', {'name': 'A', 'phone': '0501234561'}, format='json'))
        self.assertEqual(created['customer_type'], 'individual')          # the default
        hotel = body(self.client.post('/api/customers/', {'name': 'B Hotel', 'phone': '0501234562',
                                                          'customer_type': 'company'}, format='json'))
        self.assertEqual(hotel['customer_type'], 'company')

        url = f"/api/customers/{hotel['id']}/"
        for wrong in ('vip', 'Company', ''):                              # only the two values, exactly
            res = self.client.patch(url, {'customer_type': wrong}, format='json')
            self.assertEqual((res.status_code, error_fields(res)), (400, {'customer_type'}), wrong)
        self.assertEqual(Customer.objects.get(pk=hotel['id']).customer_type, 'company')
        # an edit of another field (what the form sends when the type was not touched) leaves the type alone
        res = self.client.patch(url, {'phone': '0501234563', 'notes': 'Invoice monthly'}, format='json')
        self.assertEqual((body(res)['phone'], body(res)['customer_type']), ('0501234563', 'company'))

    def test_only_the_owner_or_a_supervisor_changes_the_type_later(self):
        supervisor, driver = make_role('Supervisor', ALL), make_role('Driver', ALL)
        self.make_user('driver@shop.com', roles=[(driver, self.dxb)])
        self.make_user('supervisor@shop.com', roles=[(supervisor, self.shj)])
        can_change = lambda: body(self.client.get('/api/customers/options/'))['can_change_type']  # noqa: E731

        self.login(self.staff([(self.counter, self.dxb)]), self.dxb)     # a cashier chooses the type when adding
        hotel = body(self.client.post('/api/customers/', {'name': 'B Hotel', 'phone': '0501234562',
                                                          'customer_type': 'company'}, format='json'))
        self.assertEqual(hotel['customer_type'], 'company')
        url = f"/api/customers/{hotel['id']}/"

        for email in ('cashier@shop.com', 'driver@shop.com'):             # …but cannot change it afterwards
            self.login(email, self.dxb)
            self.assertFalse(can_change(), email)
            res = self.client.patch(url, {'customer_type': 'individual', 'notes': 'Sneaked in'}, format='json')
            self.assertEqual((res.status_code, res.data['errors'][0]['error_code']), (403, 'PERMISSION_DENIED'), email)
            saved = Customer.objects.get(pk=hotel['id'])
            self.assertEqual((saved.customer_type, saved.notes), ('company', ''), email)   # nothing was saved
            # sending the type it already has is not a change: their other edits still work
            res = self.client.patch(url, {'customer_type': 'company', 'email': 'desk@hotel.example'}, format='json')
            self.assertEqual((res.status_code, body(res)['email']), (200, 'desk@hotel.example'), email)
            self.assertEqual(self.client.put(url, {'name': 'B Hotel', 'phone': '0501234562',
                                                   'customer_type': 'individual'}, format='json').status_code, 403)

        self.login('supervisor@shop.com', self.shj)                       # a supervisor may, from any branch:
        self.assertTrue(can_change())                                     # customers are one shared list
        res = self.client.patch(url, {'customer_type': 'individual'}, format='json')
        self.assertEqual((res.status_code, body(res)['customer_type']), (200, 'individual'))

        self.login('owner@shop.com', self.dxb)
        self.assertTrue(can_change())
        res = self.client.patch(url, {'customer_type': 'company'}, format='json')
        self.assertEqual((res.status_code, body(res)['customer_type']), (200, 'company'))

    def test_a_demoted_supervisor_loses_it_at_once_even_with_a_valid_token(self):
        supervisor = make_role('Supervisor', ALL)
        self.make_user('supervisor@shop.com', roles=[(supervisor, self.dxb)])
        hotel = Customer.objects.create(name='B Hotel', phone='+971500000002', branch=self.dxb, customer_type='company')
        url = f'/api/customers/{hotel.id}/'
        self.login('supervisor@shop.com', self.dxb)
        self.assertTrue(body(self.client.get('/api/customers/options/'))['can_change_type'])

        # made a cashier; no new login, so the access token still says "Supervisor"
        UserRole.objects.filter(user__email='supervisor@shop.com').update(role=self.counter)
        self.assertFalse(body(self.client.get('/api/customers/options/'))['can_change_type'])
        res = self.client.patch(url, {'customer_type': 'individual'}, format='json')
        self.assertEqual((res.status_code, res.data['errors'][0]['error_code']), (403, 'PERMISSION_DENIED'))
        self.assertEqual(Customer.objects.get(pk=hotel.pk).customer_type, 'company')
        self.assertEqual(self.client.patch(url, {'notes': 'Still a cashier'}, format='json').status_code, 200)

        # the same for an owner who is no longer the owner
        self.login('owner@shop.com', self.dxb)
        UserRole.objects.filter(user=self.owner).update(role=self.counter)
        res = self.client.patch(url, {'customer_type': 'individual'}, format='json')
        self.assertEqual(res.status_code, 403)

    def test_customer_deleted_while_it_is_being_edited_is_a_404(self):
        self.login(self.staff([(self.counter, self.dxb)]), self.dxb)
        hotel = Customer.objects.create(name='B Hotel', phone='+971500000002', branch=self.dxb)
        check_the_input = CustomerSerializer.is_valid

        def deleted_meanwhile(serializer, **kwargs):  # after the request has read the customer, before it saves
            Customer.objects.filter(pk=hotel.pk).delete()
            return check_the_input(serializer, **kwargs)

        with mock.patch.object(CustomerSerializer, 'is_valid', autospec=True, side_effect=deleted_meanwhile):
            res = self.client.patch(f'/api/customers/{hotel.id}/', {'notes': 'Too late'}, format='json')
        self.assertEqual((res.status_code, res.data['errors'][0]['error_code']), (404, 'NOT_FOUND'))

    def test_edits_of_different_fields_do_not_undo_each_other(self):
        hotel = Customer.objects.create(name='B Hotel', phone='+971500000002', branch=self.dxb)
        stale = Customer.objects.get(pk=hotel.pk)                         # an edit of the notes reads the customer…
        Customer.objects.filter(pk=hotel.pk).update(customer_type='company', discount_percent=10)  # …someone saves first
        edit = CustomerSerializer(stale, data={'notes': 'Invoice monthly'}, partial=True)
        edit.is_valid(raise_exception=True)
        edit.save()
        hotel.refresh_from_db()
        self.assertEqual((hotel.notes, hotel.customer_type, hotel.discount_percent),
                         ('Invoice monthly', 'company', Decimal('10.00')))
        self.assertEqual(edit.data['customer_type'], 'company')          # and the answer shows what is saved

    def test_an_out_of_date_copy_cannot_write_an_old_type_back(self):
        hotel = Customer.objects.create(name='B Hotel', phone='+971500000002', branch=self.dxb, customer_type='company')

        def request_of(user):  # what the rule looks at: who it is (roles come from the database) and their branch
            return SimpleNamespace(user=user, auth={'active_branch_id': str(self.dxb.id)})

        cashier = request_of(self.make_user('cashier@shop.com', roles=[(self.counter, self.dxb)]))
        supervisor = request_of(self.make_user('supervisor@shop.com',
                                               roles=[(make_role('SUPERVISOR', ALL), self.dxb)]))  # any letter case

        stale = Customer.objects.get(pk=hotel.pk)                         # a cashier's edit reads "company"…
        Customer.objects.filter(pk=hotel.pk).update(customer_type='individual')  # …a supervisor changes it meanwhile
        edit = CustomerSerializer(stale, data={'customer_type': 'company', 'notes': 'Late'}, partial=True,
                                  context={'request': cashier})
        edit.is_valid(raise_exception=True)
        with self.assertRaises(PermissionDenied):                         # against the row as it is NOW that is a change
            edit.save()
        hotel.refresh_from_db()
        self.assertEqual((hotel.customer_type, hotel.notes), ('individual', ''))  # the supervisor's change stands

        stale = Customer.objects.get(pk=hotel.pk)                         # reads "individual"…
        Customer.objects.filter(pk=hotel.pk).update(customer_type='company')     # …someone already made it a company
        edit = CustomerSerializer(stale, data={'customer_type': 'individual', 'notes': 'Late'}, partial=True,
                                  context={'request': cashier})
        edit.is_valid(raise_exception=True)
        with self.assertRaises(PermissionDenied):                         # "unchanged" on the old copy, a change now
            edit.save()
        edit = CustomerSerializer(stale, data={'customer_type': 'individual'}, partial=True,
                                  context={'request': supervisor})
        edit.is_valid(raise_exception=True)
        edit.save()                                                       # a supervisor may
        hotel.refresh_from_db()
        self.assertEqual((hotel.customer_type, hotel.notes), ('individual', ''))

    def test_database_fills_in_the_type_for_a_server_on_the_previous_version(self):
        # what an insert from the previous version looks like: it does not know the new column
        with connection.cursor() as cursor:
            cursor.execute(
                'INSERT INTO customers (id, name, phone, email, address, notes, preferences, discount_percent,'
                ' branch_id, created_at, updated_at) VALUES (%s, %s, %s, %s, %s, %s, %s, 0, %s, now(), now())',
                [uuid.uuid4(), 'Old Server', '+971500000009', '', '', '', '{}', self.dxb.id])
        self.assertEqual(Customer.objects.get(name='Old Server').customer_type, 'individual')

    def test_owner_has_customers_menu(self):
        self.login('owner@shop.com', self.dxb)
        codes = [m['code'] for m in body(self.client.get('/api/menus/my/'))]
        self.assertIn('customers', codes)
        self.assertEqual(self.client.get('/api/customers/').status_code, 200)

    def test_branch_with_customers_cannot_be_deleted(self):
        Customer.objects.create(name='Ali', phone='+971500000001', branch=self.dxb)
        self.as_owner()
        res = self.client.delete(f'/api/branches/{self.dxb.id}/')
        self.assertEqual(res.status_code, 409)
        self.assertEqual(res.data['referenced_tables'], ['customers'])
