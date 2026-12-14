import uuid
from datetime import datetime, timedelta
from decimal import Decimal
from unittest import mock
from zoneinfo import ZoneInfo

from django.db import connection, connections, transaction
from django.test import SimpleTestCase, TransactionTestCase
from django.test.utils import CaptureQueriesContext
from django.utils import timezone
from rest_framework.test import APIClient

from accounts.models import User
from accounts.test_management import PASSWORD, Base, make_role
from accounts.tests import body, error_fields
from branches.models import Branch
from catalogue.models import PriceList
from customers.models import Customer
from orders.models import Order, Payment
from roles.models import Permission, Role, RolePermission, UserRole
from roles.seed import ensure_owner_role
from . import owner_queries
from .owner_queries import compared_periods
from .owner_views import snapshot

DUBAI = ZoneInfo('Asia/Dubai')
NOW = datetime(2026, 12, 9, 10, 0, tzinfo=DUBAI)  # a Wednesday; the shop week began on Sunday 6 December
PATHS = ('summary/', 'receivables/', 'customers/', 'shop-now/', 'dashboard/',
         'dashboard/company/', 'dashboard/individual/', 'dashboard/lapsed/', 'dashboard/new/', 'dashboard/debtors/')


def at(month, day, hour=12, minute=0, second=0):
    """A moment in 2026, shop time."""
    return datetime(2026, month, day, hour, minute, second, tzinfo=DUBAI)


class ComparedPeriodsTests(SimpleTestCase):
    """Each period is (start, end) in shop time: the same elapsed time now and in the period before."""

    def test_same_time_of_day_last_week(self):
        periods = compared_periods(NOW)  # Wednesday 9 December, 10:00
        self.assertEqual(periods['today'], ((at(12, 9, 0), at(12, 9, 10)), (at(12, 2, 0), at(12, 2, 10))))
        self.assertEqual(periods['week'], ((at(12, 6, 0), at(12, 9, 10)), (at(11, 29, 0), at(12, 2, 10))))
        self.assertEqual(periods['month'], ((at(12, 1, 0), at(12, 9, 10)), (at(11, 1, 0), at(11, 9, 10))))

    def test_week_starts_on_sunday(self):
        periods = compared_periods(at(12, 6, 9))  # a Sunday morning: the week is nine hours old
        self.assertEqual(periods['week'], ((at(12, 6, 0), at(12, 6, 9)), (at(11, 29, 0), at(11, 29, 9))))
        periods = compared_periods(at(12, 5, 23, 59, 59))  # the last second of Saturday: nearly the whole week
        self.assertEqual(periods['week'], ((at(11, 29, 0), at(12, 5, 23, 59, 59)),
                                           (at(11, 22, 0), at(11, 28, 23, 59, 59))))

    def test_at_midnight_the_new_day_is_empty_on_both_sides(self):
        periods = compared_periods(at(12, 9, 0))  # 00:00:00 in Dubai (20:00 the evening before in UTC)
        self.assertEqual(periods['today'], ((at(12, 9, 0), at(12, 9, 0)), (at(12, 2, 0), at(12, 2, 0))))
        self.assertEqual(periods['week'][0][0], at(12, 6, 0))

    def test_shorter_last_month_stops_at_its_end(self):
        self.assertEqual(compared_periods(at(3, 31, 10))['month'],  # February has no 31st
                         ((at(3, 1, 0), at(3, 31, 10)), (at(2, 1, 0), at(3, 1, 0))))
        self.assertEqual(compared_periods(at(1, 15))['month'][1],   # January looks back into last year
                         (datetime(2025, 12, 1, tzinfo=DUBAI), datetime(2025, 12, 15, 12, tzinfo=DUBAI)))


class OwnerReportTests(Base):
    """The numbers, as the owner, with the clock held at NOW. Orders are written straight to the database."""

    def setUp(self):
        super().setUp()
        clock = mock.patch('django.utils.timezone.now', return_value=NOW)
        clock.start()
        self.addCleanup(clock.stop)
        self.prices = PriceList.objects.create(name='Walk-in', is_default=True)
        self.made = 0
        self.ali = self.customer('Ali', at(12, 3))
        self.acme = self.customer('Acme Hotel', at(11, 30, 23, 59, 59), customer_type='company')
        self.as_owner()

    def customer(self, name, created, **extra):
        self.made += 1
        customer = Customer.objects.create(name=name, phone=f'+9715000000{self.made:02d}', branch=self.dxb, **extra)
        Customer.objects.filter(pk=customer.pk).update(created_at=created)
        return customer

    def order(self, total, taken, customer=None, paid='0', **extra):
        self.made += 1
        extra.setdefault('branch', self.dxb)
        order = Order.objects.create(
            number=f'T-{self.made:04d}', customer=customer or self.ali, price_list=self.prices, ready_by=taken,
            subtotal=Decimal(total), total=Decimal(total), vat_amount=Decimal('0'), paid_amount=Decimal(paid),
            created_by=self.owner, **extra)
        Order.objects.filter(pk=order.pk).update(created_at=taken)
        return order

    def get(self, path):
        res = self.client.get(f'/api/owner/{path}')
        self.assertEqual(res.status_code, 200, res.data)
        return body(res)

    @staticmethod
    def numbers(period):
        return period['sales'], period['orders'], period['average_order'], period['customers']

    def test_summary(self):
        self.order('100.00', at(12, 9, 0, 0))                             # midnight: the first moment of today
        self.order('50.50', at(12, 9, 9), self.acme)
        self.order('7.77', at(12, 9, 10, 0, 0))                           # at "now" itself: for the next report;
        #                                                                   left out of today AND of the 30 days alike
        self.order('30.02', at(12, 8, 23, 59, 59))                        # a second before midnight: yesterday
        self.order('999.00', at(12, 9, 8), status='cancelled')            # never counted
        self.order('20.00', at(12, 6, 0, 0), self.acme, branch=self.shj)  # Sunday: this week begins
        self.order('10.00', at(12, 5, 23, 59, 59))                        # Saturday: still last week
        # the same weekday last week, up to the same time of day (it is 10:00 now)
        self.order('40.00', at(12, 2, 0, 0))                              # midnight: that day begins
        self.order('8.00', at(12, 2, 9, 59, 59))                          # a second before 10:00: compared
        self.order('3.00', at(12, 2, 10, 0, 0))                           # 10:00 sharp: after "this time last week"
        self.order('2.00', at(12, 1, 23, 59, 59))                         # Tuesday: last week so far, not that day
        self.order('5.00', at(11, 29, 0, 0))                              # Sunday: last week begins
        self.order('1.00', at(11, 28, 23, 59, 59))                        # a second earlier: the week before
        # last month, the same days and hours
        self.order('6.00', at(11, 1, 0, 0))                               # midnight on the 1st: last month begins
        self.order('4.00', at(10, 31, 23, 59, 59))                        # a second earlier: October
        self.order('70.00', at(11, 9, 9, 59, 59))                         # a second before "this time last month"
        self.order('60.00', at(11, 9, 10, 0, 0))                          # 10:00 sharp: too late
        self.order('9.00', at(11, 10, 0, 0))                              # the first of the last 30 days

        d = self.get('summary/')
        self.assertEqual((d['date'], d['range']), ('2026-12-09', None))
        self.assertEqual(self.numbers(d['today']), ('150.50', 2, '75.25', 2))
        self.assertEqual((d['today']['from'], d['today']['until']), ('2026-12-09', '2026-12-09T10:00:00+04:00'))
        self.assertEqual(self.numbers(d['today']['previous']), ('48.00', 2, '24.00', 1))
        self.assertEqual((d['today']['previous']['from'], d['today']['previous']['until']),
                         ('2026-12-02', '2026-12-02T10:00:00+04:00'))
        self.assertEqual(self.numbers(d['week']), ('200.52', 4, '50.13', 2))
        self.assertEqual(self.numbers(d['week']['previous']), ('55.00', 4, '13.75', 1))
        self.assertEqual((d['week']['from'], d['week']['previous']['from'], d['week']['previous']['until']),
                         ('2026-12-06', '2026-11-29', '2026-12-02T10:00:00+04:00'))
        self.assertEqual(self.numbers(d['month']), ('263.52', 9, '29.28', 2))
        self.assertEqual(self.numbers(d['month']['previous']), ('76.00', 2, '38.00', 1))
        self.assertEqual((d['month']['previous']['from'], d['month']['previous']['until']),
                         ('2026-11-01', '2026-11-09T10:00:00+04:00'))

        days = d['last_30_days']
        self.assertEqual((len(days), days[0], days[-1]), (30, {'date': '2026-11-10', 'sales': '9.00', 'orders': 1},
                                                          {'date': '2026-12-09', 'sales': '150.50', 'orders': 2}))
        self.assertEqual((days[-2]['sales'], days[-3]), ('30.02', {'date': '2026-12-07', 'sales': '0.00', 'orders': 0}))

        shj = self.get(f'summary/?branch={self.shj.id}')
        self.assertEqual(self.numbers(shj['today']), ('0.00', 0, '0.00', 0))
        self.assertEqual(self.numbers(shj['week']), ('20.00', 1, '20.00', 1))

    def test_summary_date_range(self):
        self.order('70.00', at(11, 9, 0, 0))
        self.order('60.00', at(11, 10, 23, 59, 59), self.acme)
        self.order('1.00', at(11, 11, 0, 0))
        self.order('1.00', at(11, 8, 23, 59, 59))
        report = self.get('summary/?from=2026-11-09&to=2026-11-10')['range']
        self.assertEqual(self.numbers(report), ('130.00', 2, '65.00', 2))
        self.assertEqual(report['daily'], [{'date': '2026-11-09', 'sales': '70.00', 'orders': 1},
                                           {'date': '2026-11-10', 'sales': '60.00', 'orders': 1}])

        self.order('10.00', at(10, 5))
        self.order('10.01', at(10, 5, 13))
        tie = self.get('summary/?from=2026-10-05&to=2026-10-05')['range']
        self.assertEqual((tie['sales'], tie['average_order']), ('20.01', '10.01'))  # 10.005: a half rounds up

        def bad(query):
            res = self.client.get(f'/api/owner/summary/?{query}')
            self.assertEqual(res.status_code, 400, query)
            return error_fields(res)

        self.assertEqual(bad('from=2026-11-10&to=2026-11-09'), {'to'})   # ends before it starts
        self.assertEqual(bad('from=2026-11-10'), {'to'})                 # both are needed
        self.assertEqual(bad('to=2026-11-10'), {'from'})
        self.assertEqual(bad('from=10/11/2026&to=2026-11-10'), {'from'})
        self.assertEqual(bad('from=2025-12-08&to=2026-12-09'), {'to'})   # 367 days: one too many
        self.assertEqual(len(self.get('summary/?from=2025-12-09&to=2026-12-09')['range']['daily']), 366)
        self.assertEqual(bad('from=9999-12-31&to=9999-12-31'), {'from'})  # a typing slip, not a crash
        self.assertEqual(bad('from=2026-12-01&to=9999-12-31'), {'to'})
        self.assertEqual(bad('from=0001-01-01&to=2026-12-01'), {'from'})
        self.assertEqual(bad('from=2026-11-01&from=2026-11-09&to=2026-11-10'), {'from'})  # one of each
        self.assertEqual(bad('from=2026-11-09&to=2026-11-10&to=2026-11-12'), {'to'})
        self.assertEqual(bad('branch='), {'branch'})                     # an empty branch is not "every branch"
        self.assertEqual(bad(f'branch=&branch={self.dxb.id}'), {'branch'})   # nor is one sent twice, either way round
        self.assertEqual(bad(f'branch={self.dxb.id}&branch='), {'branch'})
        self.assertEqual(bad(f'branch={self.dxb.id}&branch={self.shj.id}'), {'branch'})
        self.assertEqual(bad('branch=dubai'), {'branch'})
        self.assertEqual(bad(f'branch={uuid.uuid4()}'), {'branch'})

    def test_receivables(self):
        self.order('100.00', at(12, 5, 10), paid='40.00')                 # 4 days old, owes 60
        self.order('50.00', at(11, 20, 10), status='collected')           # 19 days, taken away without paying
        self.order('10.00', at(12, 2, 10))                                # exactly 7 days: still 0-7
        self.order('10.00', at(12, 1, 10))                                # exactly 8 days: 8-30
        self.order('300.00', at(10, 1, 10), self.acme, paid='100.00')     # 69 days, owes 200
        self.order('7.00', at(11, 9, 10), self.acme)                      # exactly 30 days: 8-30
        self.order('7.00', at(11, 8, 10), self.acme)                      # exactly 31 days: over 30
        self.order('25.00', at(12, 8, 10), self.acme, branch=self.shj, status='ready')
        self.order('80.00', at(12, 8), paid='80.00')                      # paid in full: nothing owed
        self.order('500.00', at(12, 8), status='cancelled')               # cancelled: nothing owed

        # totals and the customer list come from ONE read of the orders, so a payment taken while
        # the report is being built can never make them disagree
        with CaptureQueriesContext(connection) as queries:
            d = self.get('receivables/')
        self.assertEqual(sum('FROM "orders"' in query['sql'] for query in queries), 1)
        self.assertEqual(sum(Decimal(c['amount']) for c in d['by_customer']), Decimal(d['amount']))
        self.assertEqual(sum(c['bills'] for c in d['by_customer']), d['bills'])
        self.assertEqual((d['amount'], d['bills'], d['customers']), ('369.00', 8, 2))
        self.assertEqual((d['company'], d['individual']), ({'amount': '239.00', 'bills': 4},
                                                           {'amount': '130.00', 'bills': 4}))
        self.assertEqual(d['collected_unpaid'], {'amount': '50.00', 'bills': 1})
        self.assertEqual(d['aging'], [{'days': '0-7', 'amount': '95.00', 'bills': 3},
                                      {'days': '8-30', 'amount': '67.00', 'bills': 3},
                                      {'days': 'over_30', 'amount': '207.00', 'bills': 2}])
        self.assertEqual(d['by_customer'], [
            {'id': str(self.acme.id), 'name': 'Acme Hotel', 'customer_type': 'company', 'amount': '239.00',
             'bills': 4, 'collected_unpaid_bills': 0, 'oldest_bill_days': 69},
            {'id': str(self.ali.id), 'name': 'Ali', 'customer_type': 'individual', 'amount': '130.00',
             'bills': 4, 'collected_unpaid_bills': 1, 'oldest_bill_days': 19},
        ])

        dxb = self.get(f'receivables/?branch={self.dxb.id}')
        self.assertEqual((dxb['amount'], dxb['by_customer'][0]['amount']), ('344.00', '214.00'))
        with CaptureQueriesContext(connection) as queries:
            paged = self.get('receivables/?page_size=1&page_number=2')
        self.assertEqual(sum('FROM "orders"' in query['sql'] for query in queries), 1)  # paging adds no read
        page = paged['by_customer']
        self.assertEqual(([c['name'] for c in page['items']], page['total_count'], page['total_pages']),
                         (['Ali'], 2, 2))
        self.assertEqual(paged['amount'], '369.00')                       # the totals are for everyone, not the page

    def test_nothing_owed(self):
        self.order('80.00', at(12, 8), paid='80.00')
        d = self.get('receivables/')
        self.assertEqual((d['amount'], d['bills'], d['customers'], d['by_customer']), ('0.00', 0, 0, []))
        self.assertEqual(d['collected_unpaid'], {'amount': '0.00', 'bills': 0})

    def test_customers(self):
        old = self.customer('Old Co', at(9, 1), customer_type='company')
        zed = self.customer('Zed', at(8, 1))
        edge = self.customer('Edge', at(8, 1))
        self.customer('Never Ordered', at(8, 1))                          # no orders at all: not "lapsed"
        self.order('400.00', at(9, 5), old)
        self.order('100.00', at(10, 1), old)                              # last real order: 69 days ago
        self.order('77.00', at(12, 8), old, status='cancelled')           # a cancelled order is not a visit
        self.order('20.00', at(10, 10, 10), edge)                         # exactly 60 days ago: not lapsed yet
        self.order('120.00', at(12, 7), zed, branch=self.shj)
        self.order('90.00', at(12, 8))
        self.order('15.00', at(11, 30, 23))                               # last month: not in this month's top

        d = self.get('customers/')
        new = d['new_this_month']                                         # Acme joined a second before the month
        self.assertEqual((new['count'], [c['name'] for c in new['recent']]), (1, ['Ali']))
        self.assertEqual(d['lapsed'], {'days': 60, 'count': 1, 'customers': [
            {'id': str(old.id), 'name': 'Old Co', 'customer_type': 'company', 'lifetime_spend': '500.00',
             'last_order_at': '2026-10-01T12:00:00+04:00'}]})
        self.assertEqual([(c['name'], c['sales'], c['orders']) for c in d['top_this_month']],
                         [('Zed', '120.00', 1), ('Ali', '90.00', 1)])

        shj = self.get(f'customers/?branch={self.shj.id}')
        self.assertEqual((shj['new_this_month']['count'], shj['lapsed']['count']), (0, 0))
        self.assertEqual([c['name'] for c in shj['top_this_month']], ['Zed'])

    def test_shop_now(self):
        self.order('10.00', at(12, 9, 9))
        self.order('10.00', at(12, 8))
        self.order('10.00', at(12, 1), status='ready', ready_at=at(12, 8))
        self.order('10.00', at(11, 20), status='ready', ready_at=at(12, 1, 10))                        # 8 days
        self.order('10.00', at(11, 20), status='ready', ready_at=at(12, 2, 10), branch=self.shj)  # exactly 7: not yet
        self.order('10.00', at(11, 20), status='collected')
        self.order('10.00', at(12, 8), status='cancelled')
        self.assertEqual(self.get('shop-now/'), {'in_production': 2, 'ready': 3, 'ready_over_7_days': 1})
        self.assertEqual(self.get(f'shop-now/?branch={self.shj.id}'),
                         {'in_production': 0, 'ready': 1, 'ready_over_7_days': 0})

    def test_dashboard_periods_and_same_weekday_cutoff(self):
        self.order('10.50', at(12, 9, 0), paid='2.25')
        self.order('20.00', at(12, 9, 9), paid='20.00', branch=self.shj)
        self.order('100.00', NOW)
        self.order('900.00', at(12, 9, 8), status='cancelled')
        self.order('30.00', at(12, 6, 0))
        self.order('40.00', at(12, 2, 9, 59, 59))
        self.order('50.00', at(12, 2, 10))
        self.order('60.00', at(11, 30, 23, 59, 59))

        periods = self.get('dashboard/')['periods']
        figures = {key: (value['sales'], value['orders'], value['paid'], value['pending'])
                   for key, value in periods.items()}
        self.assertEqual(figures, {
            'today': ('30.50', 2, '22.25', '8.25'),
            'week': ('60.50', 3, '22.25', '38.25'),
            'month': ('150.50', 5, '22.25', '128.25'),
            'last_weekday': ('40.00', 1, '0.00', '40.00'),
            'last_week': ('100.00', 2, '0.00', '100.00'),
            'last_month': ('0.00', 0, '0.00', '0.00'),
        })
        self.assertEqual(periods['last_weekday']['until'], '2026-12-02T10:00:00+04:00')
        self.assertEqual(self.get(f'dashboard/?branch={self.dxb.id}')['periods']['today']['sales'], '10.50')

    def test_dashboard_collections_group_and_page_debtors(self):
        other = self.customer('Another Company', at(11, 1), customer_type='company')
        self.order('70.00', at(12, 8), self.acme, paid='20.00')
        self.order('25.00', at(12, 8), self.acme, branch=self.shj)
        self.order('60.00', at(12, 8), other)
        self.order('40.00', at(12, 8), paid='14.00')
        self.order('90.00', at(12, 8), paid='90.00')
        self.order('900.00', at(12, 8), status='cancelled')

        self.assertEqual(self.get('dashboard/')['collections'], {
            'company': {'amount': '135.00', 'bills': 3},
            'individual': {'amount': '26.00', 'bills': 1},
        })
        page = self.get('dashboard/company/')
        self.assertEqual([{key: row[key] for key in ('id', 'name', 'amount', 'bills')} for row in page['items']], [
            {'id': str(self.acme.id), 'name': self.acme.name, 'amount': '75.00', 'bills': 2},
            {'id': str(other.id), 'name': other.name, 'amount': '60.00', 'bills': 1},
        ])
        second = self.get('dashboard/company/?page_size=1&page_number=2')
        self.assertEqual((second['total_count'], second['items']), (2, page['items'][1:]))
        shj = self.get(f'dashboard/company/?branch={self.shj.id}')
        self.assertEqual([(row['amount'], row['bills']) for row in shj['items']], [('25.00', 1)])
        self.assertEqual(self.get('dashboard/individual/')['items'][0]['id'], str(self.ali.id))

    def test_dashboard_lapsed_and_new_customers(self):
        lapsed = self.customer('Lapsed', at(9, 1))
        recent = self.customer('Recent', at(9, 1))
        self.customer('Never ordered', at(9, 1))
        self.customer('Future registration', NOW)
        self.order('10.00', at(10, 9, 10), lapsed)
        self.order('10.00', at(12, 8), lapsed, status='cancelled')
        self.order('10.00', at(10, 9, 10, 0, 1), recent)
        self.order('10.00', at(10, 1), self.acme)
        self.order('10.00', at(12, 8), self.acme, branch=self.shj)

        self.assertEqual(self.get('dashboard/')['customers'], {'lapsed': 1, 'new': 1})
        for group, expected in [('lapsed', lapsed), ('new', self.ali)]:
            with self.subTest(group=group):
                rows = self.get(f'dashboard/{group}/')['items']
                self.assertEqual([(row['id'], row['name']) for row in rows], [(str(expected.id), expected.name)])
        self.assertEqual(self.get(f'dashboard/?branch={self.dxb.id}')['customers']['lapsed'], 2)


    def test_dashboard_chart_aggregates_and_branch_isolation(self):
        order = self.order('100.50', at(12, 9, 0), paid='30.25')
        self.order('50.00', at(11, 30), customer=self.ali)
        self.order('550.00', at(12, 9, 9), customer=self.acme, branch=self.shj)
        self.order('900.00', at(12, 9, 8), status='cancelled')
        payment = Payment.objects.create(order=order, amount=Decimal('30.25'), method='card', received_by=self.owner)
        Payment.objects.filter(pk=payment.pk).update(created_at=at(12, 9, 1))
        data = self.get(f'dashboard/?branch={self.dxb.id}')

        self.assertEqual(data['periods']['month']['customers'], 1)
        self.assertEqual(data['people']['returning'], 1)
        self.assertEqual(data['people']['new_last_month'], 1)
        self.assertEqual(data['charts']['today'][0], {'date': at(12, 9, 0).isoformat(), 'sales': '100.50'})
        self.assertEqual(data['charts']['week'][-1]['sales'], '100.50')
        self.assertEqual(data['charts']['monthly'][-2:], [
            {'date': '2026-11-01', 'amount': '50.00'}, {'date': '2026-12-01', 'amount': '100.50'},
        ])
        self.assertEqual(data['charts']['payments'], [
            {'method': 'card', 'amount': '30.25'}, {'method': 'pending', 'amount': '70.25'},
        ])
        self.assertEqual(data['receivables']['aging'], ['70.25', '50.00', '0.00'])
        self.assertEqual(data['receivables']['top'][0]['bills'], 2)
        self.assertEqual(data['receivables']['top'][0]['phone'], self.ali.phone)

    def test_dashboard_lapsed_rows_rank_by_scoped_spend(self):
        first = self.customer('Oldest customer', at(8, 1))
        second = self.customer('Later customer', at(9, 1))
        self.order('75.00', at(9, 1), first)
        self.order('30.00', at(10, 1), second)
        self.order('200.00', at(10, 1), second, branch=self.shj)
        self.order('700.00', at(12, 8), first, status='cancelled')
        data = self.get(f'dashboard/?branch={self.dxb.id}')
        self.assertEqual(data['people']['lapsed_spend'], '105.00')
        self.assertEqual([(row['name'], row['amount'], row['phone']) for row in data['people']['lapsed']], [
            (first.name, '75.00', first.phone), (second.name, '30.00', second.phone),
        ])
        self.assertEqual(self.get('dashboard/')['people']['lapsed'][0]['name'], second.name)


class OwnerOnlyTests(Base):
    """Only a user holding the Owner role for the whole business gets in; it is checked on every request."""

    def statuses(self):
        return {self.client.get(f'/api/owner/{path}').status_code for path in PATHS}

    def login(self, email):
        self.client.force_authenticate(None)
        res = self.client.post('/api/auth/login/', {'email': email, 'password': PASSWORD}, format='json')
        self.assertEqual(res.status_code, 200, res.data)

    def test_not_logged_in(self):
        self.assertEqual(self.statuses(), {401})

    def test_staff_roles_are_refused(self):
        everything = ['dashboard.view', 'reports.view', 'reports.print', 'customers.view', 'orders.view']
        supervisor, driver = make_role('Supervisor', everything), make_role('Driver', ['orders.view'])
        staff = {
            'cashier': [(self.cashier, self.dxb)],
            'supervisor': [(supervisor, self.dxb)],
            'driver': [(driver, self.dxb)],
            'admin': [(self.admin, None), (supervisor, None)],   # whole business, every report permission
            'branch-owner': [(self.owner_role, self.dxb)],       # the Owner role, but for one branch only
        }
        for name, roles in staff.items():
            self.make_user(f'{name}@shop.com', roles=roles)
            self.login(f'{name}@shop.com')
            self.assertEqual(self.statuses(), {403}, name)
        res = self.client.get('/api/owner/summary/')
        self.assertEqual(res.data['errors'][0]['error_code'], 'PERMISSION_DENIED')

    def test_owner_reads_and_cannot_write(self):
        self.login('owner@shop.com')
        self.assertEqual(self.statuses(), {200})
        self.assertEqual({self.client.post(f'/api/owner/{path}').status_code for path in PATHS}, {405})

    def test_losing_the_owner_role_closes_it_at_once(self):
        self.login('owner@shop.com')
        UserRole.objects.filter(user=self.owner).delete()  # the token still says "owner"; the database decides
        self.assertEqual(self.statuses(), {403})


class SnapshotTests(TransactionTestCase):
    """
    With real commits (no test transaction around it): a change someone else saves while a
    report is being built must not show up in half of it. Makes all the data it needs itself.
    """

    def owner_and_order(self, **extra):
        """The owner and one AED 100 order taken just now."""
        owner = User.objects.create_user(email='owner@shop.com', password=PASSWORD, full_name='Owner')
        UserRole.objects.create(user=owner, role=ensure_owner_role(Role, RolePermission, Permission))
        branch = Branch.objects.create(name='Dubai Marina', code='DXB1')
        order = Order.objects.create(
            number='T-0001', branch=branch, created_by=owner, ready_by=timezone.now(),
            customer=Customer.objects.create(name='Ali', phone='+971500000001', branch=branch),
            price_list=PriceList.objects.create(name='Walk-in', is_default=True),
            subtotal=Decimal('100.00'), total=Decimal('100.00'), vat_amount=Decimal('0'), **extra)
        return owner, order

    def test_an_order_saved_just_after_the_report_started_is_in_none_of_it(self):
        owner, order = self.owner_and_order(status='cancelled')  # not counted yet
        shop_time = timezone.localtime
        today = shop_time().date().isoformat()

        def an_order_lands_right_after(*args, **kwargs):
            if args or kwargs:  # other callers converting a time: leave them alone
                return shop_time(*args, **kwargs)
            moment = shop_time()  # the report takes its "now"; a second later (by its time stamp) an order is saved
            other = connections.create_connection('default')
            try:
                with other.cursor() as cursor:
                    cursor.execute('UPDATE orders SET status = %s, created_at = %s WHERE id = %s',
                                   ['received', moment + timedelta(seconds=1), order.id])
            finally:
                other.close()
            return moment

        client = APIClient()
        client.force_authenticate(owner)
        with mock.patch.object(timezone, 'localtime', side_effect=an_order_lands_right_after):
            res = client.get(f'/api/owner/summary/?from={today}&to={today}')
        self.assertEqual(res.status_code, 200, res.data)
        self.assertEqual(Order.objects.get().status, 'received')  # it really was saved during the report

        d = body(res)  # the snapshot was taken before "now": the order is in no figure, the whole-day range included
        self.assertEqual((d['today']['sales'], d['last_30_days'][-1]['sales']), ('0.00', '0.00'))
        self.assertEqual((d['range']['sales'], d['range']['daily']), ('0.00', [
            {'date': today, 'sales': '0.00', 'orders': 0}]))

    def test_an_order_cancelled_mid_report_is_in_all_of_it_or_none(self):
        owner, order = self.owner_and_order()
        read_daily_sales = owner_queries.daily_sales

        def someone_cancels_the_order_first(*args, **kwargs):
            other = connections.create_connection('default')  # a second session; it commits at once
            try:
                with other.cursor() as cursor:
                    cursor.execute('UPDATE orders SET status = %s WHERE id = %s', ['cancelled', order.id])
            finally:
                other.close()
            return read_daily_sales(*args, **kwargs)

        client, today = APIClient(), timezone.localdate().isoformat()
        client.force_authenticate(owner)
        with mock.patch.object(owner_queries, 'daily_sales', side_effect=someone_cancels_the_order_first):
            res = client.get(f'/api/owner/summary/?from={today}&to={today}')  # totals are read, then the days
        self.assertEqual(res.status_code, 200, res.data)
        self.assertEqual(Order.objects.get().status, 'cancelled')  # it really was saved during the report

        d = body(res)  # every figure is from the moment before the cancellation
        self.assertEqual((d['today']['sales'], d['last_30_days'][-1]['sales']), ('100.00', '100.00'))
        self.assertEqual((d['range']['sales'], d['range']['daily']), ('100.00', [
            {'date': today, 'sales': '100.00', 'orders': 1}]))
        self.assertEqual(body(client.get('/api/owner/summary/'))['today']['sales'], '0.00')  # the next report has it

    def test_snapshot_is_never_skipped_silently(self):
        with snapshot():  # on its own: the real thing
            with connection.cursor() as cursor:
                cursor.execute('SHOW transaction_isolation')
                isolation = cursor.fetchone()[0]
                cursor.execute('SHOW transaction_read_only')
                read_only = cursor.fetchone()[0]
        self.assertEqual((isolation, read_only), ('repeatable read', 'on'))

        with transaction.atomic():  # inside someone else's transaction it cannot work: it says so
            with self.assertRaises(RuntimeError):
                with snapshot():
                    pass
