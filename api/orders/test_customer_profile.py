"""The customer page: summary, order filter and payments."""
from datetime import datetime, timedelta
from unittest.mock import patch

from accounts.test_management import PASSWORD, make_role
from accounts.tests import body, error_fields
from customers.models import Customer
from .models import Order, Payment
from .tests import DUBAI, D, OrderFixture

NOW = datetime(2026, 12, 30, 12, 0, tzinfo=DUBAI)


class CustomerProfileTests(OrderFixture):
    def setUp(self):
        super().setUp()
        self.other = Customer.objects.create(name='Omar', phone='+971507654321', branch=self.dxb)

    def make(self, total, paid='0', *, days_ago=0, customer=None, branch=None, status=Order.Status.COLLECTED):
        order = Order.objects.create(
            number=f'T-{Order.objects.count() + 1}', branch=branch or self.dxb, customer=customer or self.customer,
            price_list=self.walk_in, status=status, ready_by=NOW, subtotal=D(total), total=D(total),
            vat_amount=D('0'), created_by=self.cashier_user)
        Order.objects.filter(pk=order.pk).update(created_at=NOW - timedelta(days=days_ago))
        if D(paid):
            Payment.objects.create(order=order, amount=D(paid), method='cash', received_by=self.cashier_user)
            Order.objects.filter(pk=order.pk).update(paid_amount=D(paid))
        return order

    def url(self, part, customer=None):
        return f'/api/customers/{(customer or self.customer).pk}/{part}/'

    def summary(self, customer=None):
        with patch('orders.customer_profile.timezone.localdate', return_value=NOW.date()):
            res = self.client.get(self.url('summary', customer))
        self.assertEqual(res.status_code, 200, res.data)
        return body(res)

    def test_summary(self):
        self.make('100', '100', days_ago=30)
        self.make('50', '20', days_ago=20)
        self.make('60', days_ago=10, status=Order.Status.READY)
        self.make('999', days_ago=1, status=Order.Status.CANCELLED)      # only counted as cancelled
        self.make('77', customer=self.other)
        data = self.summary()
        self.assertEqual((data['orders'], data['cancelled_orders'], data['ready'], data['in_workshop']), (3, 1, 1, 0))
        self.assertEqual((data['total_ordered'], data['total_paid'], data['average_order']), ('210.00', '120.00', '70.00'))
        self.assertEqual((data['balance'], data['unpaid_orders'], data['due_other_branches']), ('90.00', 2, '0.00'))
        self.assertEqual((data['days_since_last_order'], data['days_between_orders']), (10, 10))
        self.assertEqual(data['first_order_at'], NOW - timedelta(days=30))

    def test_customer_without_orders(self):
        data = self.summary()
        self.assertEqual((data['orders'], data['balance'], data['average_order']), (0, '0.00', '0.00'))
        self.assertEqual((data['first_order_at'], data['days_since_last_order'], data['days_between_orders'],
                          data['popular_items']), (None, None, None, []))

    def test_popular_items(self):
        for _ in range(2):
            self.assertEqual(self.client.post('/api/orders/', self.kandura_only(), format='json').status_code, 201)
        self.assertEqual(self.summary()['popular_items'], [{'item_name': 'Kandura', 'orders': 2}])

    def kandura_only(self):
        return {'customer': str(self.customer.id), 'payment_method': 'on_collection', 'paid_amount': '0',
                'lines': [{'item': str(self.kandura.id), 'service': str(self.wash.id), 'quantity': '3'}]}

    def test_other_branch_orders_stay_there_but_the_debt_matches_the_customer_list(self):
        self.make('40')
        self.make('25', '5', branch=self.shj)
        data = self.summary()
        self.assertEqual((data['orders'], data['total_ordered'], data['unpaid_orders']), (1, '40.00', 1))
        self.assertEqual((data['balance'], data['due_other_branches']), ('60.00', '20.00'))
        listed = next(c for c in body(self.client.get('/api/customers/')) if c['id'] == str(self.customer.pk))
        self.assertEqual(listed['balance'], data['balance'])
        self.assertEqual(body(self.client.get(self.url('payments'))), [])              # taken at the other branch
        rows = body(self.client.get('/api/orders/', {'customer': str(self.customer.pk)}))
        self.assertEqual([r['total'] for r in rows], ['40.00'])
        self.login(self.shj)
        self.assertEqual([p['amount'] for p in body(self.client.get(self.url('payments')))], ['5.00'])

    def test_order_filter(self):
        mine = self.make('40')
        self.make('30', customer=self.other)
        rows = body(self.client.get('/api/orders/', {'customer': str(self.customer.pk)}))
        self.assertEqual([r['id'] for r in rows], [str(mine.pk)])
        res = self.client.get('/api/orders/', {'customer': 'nobody'})
        self.assertEqual((res.status_code, error_fields(res)), (400, {'customer'}))

    def test_payments(self):
        order = self.make('100', '100')
        Payment.objects.create(order=order, kind='refund', amount=D('10'), method='cash', reason='Stain',
                               received_by=self.cashier_user)
        self.make('30', '30', customer=self.other)
        rows = body(self.client.get(self.url('payments')))
        self.assertEqual([(r['kind'], r['amount'], r['order_number'], r['method_name']) for r in rows],
                         [('refund', '10.00', order.number, 'Cash'), ('payment', '100.00', order.number, 'Cash')])

    def test_permissions(self):
        self.client.post('/api/auth/logout/')
        self.assertEqual(self.client.get(self.url('summary')).status_code, 401)
        cases = [('orders', ['orders.view'], 403, 403), ('customers', ['customers.view'], 403, 403),
                 ('looker', ['customers.view', 'orders.view'], 200, 403),
                 ('money', ['customers.view', 'payments.view'], 403, 200)]
        for name, codes, summary, payments in cases:
            self.make_user(f'{name}@shop.com', roles=[(make_role(name, codes), self.dxb)])
            self.client.post('/api/auth/login/', {'email': f'{name}@shop.com', 'password': PASSWORD,
                                                 'branch_id': str(self.dxb.id)}, format='json')
            self.assertEqual(self.client.get(self.url('summary')).status_code, summary, name)
            self.assertEqual(self.client.get(self.url('payments')).status_code, payments, name)

    def test_unknown_customer(self):
        self.assertEqual(self.client.get(f'/api/customers/{self.dxb.pk}/summary/').status_code, 404)
        self.assertEqual(self.client.get(f'/api/customers/{self.dxb.pk}/payments/').status_code, 404)
