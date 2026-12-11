from datetime import timedelta

from django.utils import timezone

from accounts.test_management import PASSWORD, make_role
from accounts.tests import body, error_fields
from orders.models import Order
from orders.tests import OrderFixture
from roles.models import UserRole


class ReportsTests(OrderFixture):
    """Each test order: 3 Kandura (8.50) + stain 5 + 2.5 kg laundry (30 minimum) = 60.50, 4 pieces."""

    def setUp(self):
        super().setUp()
        viewer = make_role('Reports', ['dashboard.view', 'reports.view', 'reports.print'])
        UserRole.objects.create(user=self.cashier_user, role=viewer, branch=self.dxb)
        self.login(self.dxb)

    def move(self, order, to):
        return self.client.post('/api/production/move/', {'orders': [order['id']], 'to': to}, format='json')

    def test_dashboard(self):
        a = body(self.order(payment_method='cash', paid_amount='20'))
        body(self.order())
        self.move(a, 'ready')

        d = body(self.client.get('/api/dashboard/'))
        today = d['today']
        self.assertEqual((today['sales']['orders'], today['sales']['pieces'], today['sales']['sales']), (2, 8, '121.00'))
        self.assertEqual((today['sales']['vat'], today['sales']['sales_excl_vat']), ('5.76', '115.24'))
        self.assertEqual((today['collected']['net'], today['collected']['methods'][0]['method']), ('20.00', 'cash'))
        self.assertEqual(d['yesterday']['sales']['orders'], 0)

        ops = d['operations']
        self.assertEqual([(w['code'], w['orders']) for w in ops['wip']],
                         [('received', 1), ('washing', 0), ('ironing', 0), ('packing', 0), ('ready', 1)])
        self.assertEqual((ops['ready_to_collect'], ops['overdue']), (1, 0))
        self.assertEqual(ops['uncollected_aging'][0], {'days': '0-2', 'orders': 1})

        self.assertEqual(d['on_time_30_days'], {'ready': 1, 'on_time': 1, 'percent': 100})
        self.assertEqual((d['receivables']['total'], d['receivables']['customers']), ('101.00', 1))
        self.assertEqual((d['series_range'], len(d['series'])), ('7d', 7))
        self.assertEqual((d['series'][-1]['orders'], d['series'][-1]['sales'], d['series'][-1]['collected']),
                         (2, '121.00', '20.00'))
        self.assertEqual(d['series'][0], {'date': d['series'][0]['date'], 'orders': 0, 'sales': '0.00', 'collected': '0.00'})
        self.assertEqual([i['item_name'] for i in d['top_items_30_days']], ['Kandura', 'Laundry by weight'])

        # both orders still owe money: the oldest first
        unpaid = d['attention']['unpaid']
        self.assertEqual((unpaid['count'], [o['balance'] for o in unpaid['orders']]), (2, ['40.50', '60.50']))
        self.assertEqual((d['attention']['overdue']['count'], d['attention']['not_collected']['count']), (0, 0))

        # other ranges
        self.assertEqual(len(body(self.client.get('/api/dashboard/?range=30d'))['series']), 30)
        self.assertEqual(len(body(self.client.get('/api/dashboard/?range=month'))['series']), timezone.localdate().day)
        self.assertEqual(error_fields(self.client.get('/api/dashboard/?range=year')), {'range'})

    def test_ready_but_not_collected(self):
        order = body(self.order())
        self.move(order, 'ready')
        Order.objects.filter(pk=order['id']).update(ready_at=timezone.now() - timedelta(days=8))
        waiting = body(self.client.get('/api/dashboard/'))['attention']['not_collected']
        self.assertEqual((waiting['count'], waiting['orders'][0]['number']), (1, order['number']))

    def test_overdue_and_late(self):
        late = body(self.order())
        Order.objects.filter(pk=late['id']).update(ready_by=timezone.now() - timedelta(hours=3))
        ops = body(self.client.get('/api/dashboard/'))['operations']
        self.assertEqual((ops['overdue'], ops['oldest_overdue']['number']), (1, late['number']))
        overdue = body(self.client.get('/api/dashboard/'))['attention']['overdue']
        self.assertEqual((overdue['count'], overdue['orders'][0]['id']), (1, late['id']))
        self.move(late, 'ready')  # ready after its ready-by: not on time
        self.assertEqual(body(self.client.get('/api/dashboard/'))['on_time_30_days']['percent'], 0)

    def test_daily_summary_with_cash_up(self):
        self.order(payment_method='cash', paid_amount='60.50')
        self.client.post('/api/shifts/close/', {'counted_cash': '160.50'}, format='json')  # float 100 + 60.50
        day = body(self.client.get('/api/reports/daily/'))
        self.assertEqual((day['sales']['orders'], day['collected']['net'], day['branch_code']), (1, '60.50', 'DXB1'))
        self.assertEqual([(c['expected_cash'], c['difference']) for c in day['cash_ups']], [('160.50', '0.00')])

        empty = body(self.client.get('/api/reports/daily/?date=2020-01-01'))
        self.assertEqual((empty['sales']['orders'], empty['sales']['sales'], empty['collected']['net']),
                         (0, '0.00', '0.00'))
        self.assertEqual(error_fields(self.client.get('/api/reports/daily/?date=today')), {'date'})

    def test_orders_csv(self):
        self.order(payment_method='cash', paid_amount='20')
        today = timezone.localdate().isoformat()
        res = self.client.get(f'/api/reports/orders.csv?from={today}&to={today}')
        self.assertEqual(res.status_code, 200)
        self.assertIn('text/csv', res['Content-Type'])
        self.assertIn('attachment; filename="orders-DXB1-', res['Content-Disposition'])
        lines = res.content.decode('utf-8-sig').strip().splitlines()
        self.assertTrue(lines[0].startswith('Order,Taken,Customer,Phone,Status'))
        self.assertEqual(len(lines), 2)
        self.assertIn('DXB1-00001', lines[1])
        self.assertIn('60.50', lines[1])

        self.assertEqual(error_fields(self.client.get('/api/reports/orders.csv?from=2026-02-01&to=2026-01-01')), {'to'})

    def test_permissions(self):
        self.order()
        clerk = make_role('Clerk', ['orders.view', 'reports.view'])
        self.make_user('clerk@shop.com', roles=[(clerk, self.dxb)])
        self.client.post('/api/auth/login/', {'email': 'clerk@shop.com', 'password': PASSWORD}, format='json')
        self.assertEqual(self.client.get('/api/dashboard/').status_code, 403)
        self.assertEqual(self.client.get('/api/reports/daily/').status_code, 200)
        self.assertEqual(self.client.get('/api/reports/orders.csv').status_code, 403)  # export needs reports.print
        # the dashboard alone shows how many orders need attention, not which orders or whose
        self.make_user('watcher@shop.com', roles=[(make_role('Watcher', ['dashboard.view']), self.dxb)])
        self.client.post('/api/auth/login/', {'email': 'watcher@shop.com', 'password': PASSWORD}, format='json')
        unpaid = body(self.client.get('/api/dashboard/'))['attention']['unpaid']
        self.assertEqual((unpaid['count'], unpaid['orders']), (1, []))
