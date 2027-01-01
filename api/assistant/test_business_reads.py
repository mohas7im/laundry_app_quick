import json
from datetime import date
from unittest.mock import patch
from uuid import uuid4

from django.test import SimpleTestCase

from accounts.test_management import Base
from cashier.models import Shift
from catalogue.models import Item, Price, PriceList, Service, Upcharge
from customers.models import Customer
from masters.models import CommonMaster
from masters.registry import ITEM_CATEGORY, PRICING_TYPE, UPCHARGE_TYPE
from orders.models import Order, OrderLine, OrderLineUpcharge, OrderStatusHistory, Payment
from reports.test_owner import NOW, at

from .models import ConversationTurn, ToolAudit, Usage, VoiceLease
from .response_blocks import BLOCK_TYPES
from .statements import find_period, statement_period
from .tests import ENV, ROOT, USAGE
from .tools import TOOLS

NEW_YEAR = date(2027, 1, 1)
DECEMBER = (date(2026, 12, 1), date(2026, 12, 31))


class BusinessReadTests(Base):
    def setUp(self):
        super().setUp()
        clock = patch('django.utils.timezone.now', return_value=NOW)
        clock.start()
        self.addCleanup(clock.stop)
        self.as_owner()
        self.prices = PriceList.objects.create(name='Synthetic walk-in list', is_default=True)
        self.company = self.customer('Synthetic Linen Co', '+971000000101', self.shj, Customer.Type.COMPANY)
        self.outside = self.customer('Synthetic Other Branch', '+971000000102', self.shj)
        self.person = self.customer('Synthetic Individual', '+971000000103', self.dxb)
        self.staff = self.make_user(roles=[(self.cashier, self.dxb)])
        self.inside = self.order(self.company, self.dxb, at(12, 7), '100.00', '20.00',
                                 status=Order.Status.RECEIVED, discount_amount='5.00')
        self.other = self.order(self.company, self.shj, at(12, 8), '360.00', '10.00')
        self.scope = f'?branch={self.dxb.pk}'

    def customer(self, name, phone, branch, kind=Customer.Type.INDIVIDUAL):
        row = Customer.objects.create(name=name, phone=phone, branch=branch, customer_type=kind,
                                      notes='Synthetic handling note', address='Synthetic address')
        Customer.objects.filter(pk=row.pk).update(created_at=at(10, 1))
        return row

    def order(self, customer, branch, when, total, paid='0.00', **kwargs):
        row = Order.objects.create(number=f'T-{uuid4().hex[:15]}', customer=customer, branch=branch,
                                   price_list=self.prices, created_by=self.staff, subtotal=total, total=total,
                                   paid_amount=paid, vat_amount='0.00', ready_by=when, **kwargs)
        Order.objects.filter(pk=row.pk).update(created_at=when)
        return row

    def event(self, model, timestamp, **kwargs):
        row = model.objects.create(**kwargs)
        model.objects.filter(pk=row.pk).update(**{timestamp: at(12, 8)})
        return row

    def request_tool(self, name, filters=None, *, scope=None, lease=None):
        data = {'name': name, 'arguments': filters or {}}
        if lease:
            data['lease'] = str(lease.pk)
        return self.client.post(ROOT + 'tool/' + (self.scope if scope is None else scope), data, format='json')

    def read(self, name, args=None, **kwargs):
        response = self.request_tool(name, args, **kwargs)
        self.assertEqual(response.status_code, 200, response.data)
        self.assertEqual(response['Cache-Control'], 'no-store')
        return response.data['data']['data']

    def test_customer_search_profiles_payments_notes_and_scope(self):
        self.event(Payment, 'created_at', order=self.inside, amount='20.00', method=Order.PaymentMethod.CARD,
                   received_by=self.staff)
        self.event(Payment, 'created_at', order=self.other, amount='10.00', method=Order.PaymentMethod.CASH,
                   received_by=self.staff)
        for query in ('linen', '+971 (00) 000-0101', '0000101'):
            with self.subTest(query=query):
                row, = self.read('find_customers', {'query': query, 'type': 'company'})['items']
                self.assertEqual(row, {
                    'id': str(self.company.pk), 'name': self.company.name, 'company': self.company.name,
                    'type': 'Company', 'phone': self.company.phone, 'first_order_date': '2026-12-07',
                    'last_order_date': '2026-12-07', 'order_count': 1, 'total_spent': '100.00', 'balance_due': '80.00',
                })
        self.assertEqual(self.read('find_customers', {'query': 'linen', 'type': 'individual'})['items'], [])
        self.assertEqual(self.read('find_customers', {'query': 'Other Branch'})['items'], [])
        args = {'customer_id': str(self.company.pk)}
        profile = self.read('customer_profile', args)
        self.assertEqual(profile['payments']['items'][0]['number'], self.inside.number)
        self.assertEqual(profile['orders']['items'][0]['id'], str(self.inside.pk))
        self.assertEqual(profile['notes']['text'], self.company.notes)
        self.assertNotIn(self.other.number, json.dumps(profile))
        self.assertEqual(self.read('customer_profile', args, scope='')['customer']['total_spent'], '460.00')
        self.assertEqual(self.request_tool('customer_profile', {'customer_id': str(self.outside.pk)}).status_code, 404)
        self.assertEqual(ToolAudit.objects.filter(name='customer_profile').last().outcome, 'not_found')

    def test_customer_rankings_and_aging_exclude_cancelled_orders(self):
        self.order(self.person, self.dxb, at(11, 1), '60.00')
        self.order(self.person, self.dxb, at(11, 29), '5.00')
        self.order(self.person, self.dxb, at(12, 8), '999.00', status=Order.Status.CANCELLED)
        self.order(self.person, self.shj, at(12, 8), '60.00')
        for by in ('spend', 'orders', 'balance'):
            row, = self.read('top_customers', {'period': 'month', 'by': by})['items']
            self.assertEqual(row['id'], str(self.company.pk))
        company, = self.read('top_customers', {'period': 'month'})['items']
        self.assertEqual(company['phone'], self.company.phone)
        lapsed, = self.read('lapsed_customers', {'days': 7})['items']
        self.assertEqual(lapsed['phone'], self.person.phone)
        old, recent = self.read('money_due_by_customer', {'aging': True})['items']
        self.assertEqual(old['balance_due'], '65.00')
        self.assertEqual(old['aging'], {'Over 30 days': '60.00', '8-30 days': '5.00', '0-7 days': '0.00'})
        self.assertEqual(recent['company'], self.company.name)
        self.assertEqual(recent['balance_due'], '80.00')
        self.assertNotIn('aging', self.read('money_due_by_customer', {'aging': False})['items'][0])

    def test_strict_arguments_and_bounded_pages(self):
        for index in range(10, 16):
            self.customer(f'Synthetic Page {index}', f'+971000000{index:03}', self.dxb)
        first = self.read('find_customers', {'query': 'Synthetic Page'})
        self.assertEqual(len(first['items']), 5)
        second = self.read('find_customers', {'query': 'Synthetic Page', 'page_number': first['next_page']})
        self.assertEqual(len(second['items']), 1)
        self.assertIsNone(second['next_page'])
        self.assertNotIn(second['items'][0], first['items'])
        for name, args in (
            ('find_customers', {'query': '    '}), ('find_customers', {'query': 'x' * 121}),
            ('find_customers', {'query': 'a\x00b'}),
            ('find_customers', {'query': 'x', 'page_number': True}), ('services', {'page_number': 100001}),
            ('find_orders', {'filters': {'customer': 'invalid'}}),
            ('find_orders', {'filters': {'overdue': 1}}),
            ('find_orders', {'filters': {'unknown': 'value'}}),
            ('find_orders', {'filters': {'from_date': '2026-02-30'}}),
            ('find_orders', {'filters': {'from_date': '2026-12-08', 'to_date': '2026-12-07'}}),
            ('find_orders', {'filters': {'from_date': '2025-01-01', 'to_date': '2026-12-07'}}),
            ('order_detail', {'order_id': 'invalid'}), ('lapsed_customers', {'days': 0}),
        ):
            with self.subTest(name=name, args=args):
                self.assertEqual(self.request_tool(name, args).status_code, 400)
        Customer.objects.filter(pk=self.company.pk).update(notes='a' * 601)
        profile = {'customer_id': str(self.company.pk), 'section': 'notes'}
        self.assertEqual(len(self.read('customer_profile', profile)['text']), 600)
        self.assertEqual(self.read('customer_profile', {**profile, 'page_number': 2})['text'], 'a')

    def test_filters_order_detail_and_catalogue_prices(self):
        service = Service.objects.create(name='Synthetic Wash', ready_days=2)
        item = Item.objects.create(name='Synthetic Shirt', category=CommonMaster.of(ITEM_CATEGORY).first(),
                                   pricing_type=CommonMaster.of(PRICING_TYPE).get(code='unit'))
        price = Price.objects.create(price_list=self.prices, item=item, service=service,
                                     price='25.00', express_price='30.00', min_price='15.00')
        line = OrderLine.objects.create(order=self.inside, item=item, service=service, item_name=item.name,
                                        service_name=service.name, pricing_type='unit', quantity='2.000',
                                        unit_price='25.00', upcharge_total='5.00', line_total='55.00')
        upcharge = Upcharge.objects.create(name='Synthetic Upcharge', charge_type=CommonMaster.of(UPCHARGE_TYPE).first(),
                                           amount='5.00')
        OrderLineUpcharge.objects.create(line=line, upcharge=upcharge, name=upcharge.name, charge_type='amount',
                                         rate='5.00', amount='5.00')
        self.event(OrderStatusHistory, 'changed_at', order=self.inside, status=Order.Status.RECEIVED,
                   note='Edited: Synthetic order correction', changed_by=self.owner)
        self.event(Payment, 'created_at', order=self.inside, amount='20.00', method=Order.PaymentMethod.CASH,
                   received_by=self.staff)
        filters = {'status': 'received', 'from_date': '2026-12-07', 'to_date': '2026-12-07',
                   'overdue': True, 'customer': str(self.company.pk), 'branch': str(self.dxb.pk)}
        result, = self.read('find_orders', {'filters': filters})['items']
        self.assertEqual(result['id'], str(self.inside.pk))
        for branch in (str(self.shj.pk), self.shj.name, self.shj.code):
            self.assertEqual(self.read('find_orders', {'filters': {'branch': branch}})['items'], [])
        for branch in (self.dxb.name, self.dxb.code):
            local, = self.read('find_orders', {'filters': {'branch': branch}})['items']
            self.assertEqual(local['id'], str(self.inside.pk))
        self.assertEqual(self.read('find_orders', {'filters': {'overdue': False}})['items'], [])
        result = self.read('order_detail', {'order_id': str(self.inside.pk)})
        self.assertEqual(result['order']['taken_by'], self.staff.full_name)
        self.assertEqual(result['items']['items'][0]['unit_price'], '25.00')
        self.assertEqual(result['upcharges']['items'][0]['amount'], '5.00')
        self.assertEqual(result['history']['items'][0]['changed_by'], self.owner.full_name)
        self.assertEqual(result['payments']['items'][0]['amount'], '20.00')
        self.assertEqual(self.request_tool('order_detail', {'order_id': str(self.other.pk)}).status_code, 404)
        lists, = self.read('price_list', {'section': 'lists'})['items']
        self.assertEqual(lists['id'], str(price.price_list_id))
        prices, = self.read('price_list', {'price_list_id': lists['id'], 'query': 'shirt'})['items']
        self.assertEqual((prices['price'], prices['express_price'], prices['minimum_price']),
                         ('25.00', '30.00', '15.00'))
        services = self.read('services')['items']
        self.assertEqual(next(row for row in services if row['id'] == str(service.pk))['ready_days'], 2)

    def test_staff_cash_refunds_status_edits_and_cash_up_are_scoped(self):
        for status, note in [('ready', ''), ('collected', ''), ('ready', 'Edited: correction'),
                             ('ready', 'Edited: Price changed: item'), ('ready', 'Custom item: item')]:
            self.event(OrderStatusHistory, 'changed_at', order=self.inside, status=status, note=note,
                       changed_by=self.staff)
        self.event(OrderStatusHistory, 'changed_at', order=self.other, status='ready', changed_by=self.owner)
        for kind, amount, order, method in [
            ('payment', '20.00', self.inside, 'cash'), ('refund', '3.00', self.inside, 'cash'),
            ('payment', '10.00', self.other, 'cash'), ('payment', '50.00', self.inside, 'card'),
        ]:
            self.event(Payment, 'created_at', order=order, amount=amount, kind=kind, method=method,
                       received_by=self.staff)
        for branch, counted in [(self.dxb, '15.00'), (self.shj, '99.00')]:
            Shift.objects.create(branch=branch, opened_by=self.staff, opening_float='0.00', closed_at=at(12, 8),
                                 expected_cash='17.00', counted_cash=counted)
        performance = self.read('staff_performance', {'period': 'month'})
        self.assertIn('not recorded', performance['driver_activity'])
        row, = performance['items']
        self.assertEqual(row, {
            'staff_id': str(self.staff.pk), 'name': self.staff.full_name, 'orders_taken': 1,
            'discounted_orders_taken': 1, 'discounts_on_orders_taken': '5.00', 'marked_ready': 1,
            'marked_collected': 1, 'order_edits': 1, 'cash_received': '20.00', 'cash_refunded': '3.00',
            'closed_shifts_counted': 1, 'cash_up_difference': '-2.00',
        })

    @patch.dict('os.environ', ENV)
    @patch('assistant.chat.post_json')
    def test_chat_receives_detail_and_audit_keeps_only_safe_argument_summary(self, provider):
        provider.side_effect = [
            {'usage': USAGE, 'stop_reason': 'tool_use', 'content': [{
                'type': 'tool_use', 'id': 'search', 'name': 'find_customers',
                'input': {'query': self.company.phone, 'type': 'company', 'page_number': 1},
            }]},
            {'usage': USAGE, 'stop_reason': 'end_turn', 'content': [
                {'type': 'text', 'text': f'Call {self.company.name} about AED 80.00.'}
            ]},
        ]
        response = self.client.post(ROOT + 'chat/' + self.scope, {'question': 'Who should I call?'}, format='json')
        self.assertEqual(response.status_code, 200, response.data)
        payload = provider.call_args.args[2]
        result = json.loads(payload['messages'][-1]['content'][0]['content'])
        self.assertEqual(result['data']['items'][0]['phone'], self.company.phone)
        self.assertIn(self.company.name, response.data['data']['answer'])
        audit = ToolAudit.objects.get(name='find_customers')
        self.assertEqual(audit.arguments_summary, {'query': 'provided', 'type': 'company', 'page_number': 1})
        self.assertEqual(audit.outcome, 'ok')
        self.assertEqual(audit.scope, str(self.dxb.pk))

    @patch.dict('os.environ', ENV)
    @patch('assistant.realtime.post', return_value=b'v=0\r\nsynthetic SDP answer')
    @patch('assistant.realtime.post_json', return_value={'value': 'synthetic-secret'})
    def test_talk_advertises_tools_and_uses_lease_scope(self, mint, connect):
        response = self.client.post(ROOT + 'voice/' + self.scope, {'sdp': 'v=0\r\nsynthetic SDP offer'}, format='json')
        self.assertEqual(response.status_code, 200, response.data)
        session = mint.call_args.args[2]['session']
        self.assertIn('Read a phone number aloud only when Boss explicitly asks', session['instructions'])
        self.assertSetEqual({tool['name'] for tool in session['tools'] if tool['name'] in TOOLS}, set(TOOLS))
        lease = VoiceLease.objects.get(pk=response.data['data']['lease'])
        self.assertIsInstance(lease.usage, Usage)
        row, = self.read('find_customers', {'query': 'Linen'}, scope=f'?branch={self.shj.pk}', lease=lease)['items']
        self.assertEqual(row['total_spent'], '100.00')
        self.assertEqual(row['phone'], self.company.phone)
        self.client.force_authenticate(self.staff)
        for name in TOOLS:
            with self.subTest(tool=name):
                self.assertEqual(self.request_tool(name, lease=lease).status_code, 403)

    def test_figures_scope_and_received_money(self):
        self.order(self.person, self.dxb, at(12, 1), '40.00', '40.00', status=Order.Status.COLLECTED)
        self.order(self.person, self.dxb, at(12, 2), '999.00', status=Order.Status.CANCELLED)
        self.order(self.person, self.dxb, at(11, 5), '50.00', '50.00')
        self.event(Payment, 'created_at', order=self.inside, amount='20.00', method=Order.PaymentMethod.CARD,
                   received_by=self.staff)
        report = self.read('period_report', {'from_date': '2026-12-01', 'to_date': '2026-12-31'})
        self.assertEqual((report['sales'], report['orders'], report['paid'], report['still_unpaid']),
                         ('140.00', 2, '60.00', '80.00'))
        self.assertEqual((report['cancelled_orders'], report['returning_customers']), (1, 1))
        self.assertEqual(report['money_received']['total'], '20.00')
        self.assertEqual(report['money_received']['by_method'], [{'method': 'Card', 'amount': '20.00'}])
        self.assertEqual(report['money_received']['for_orders_from_before_these_dates'], '0.00')
        day_after = self.read('period_report', {'from_date': '2026-12-08', 'to_date': '2026-12-08'})
        self.assertEqual(day_after['money_received']['for_orders_from_before_these_dates'], '20.00')
        self.assertEqual(sum(week['orders'] for week in report['weekly']), 2)
        self.assertEqual((report['previous']['from'], report['previous']['sales']), ('2026-11-22', '0.00'))
        self.assertEqual(self.read('period_report', {'from_date': '2026-12-01', 'to_date': '2026-12-31'}, scope='')['sales'],
                         '500.00')

    def test_bad_ranges_are_refused(self):
        for first, last in (('2026-12-10', '2026-12-01'), ('2020-01-01', '2026-12-01'), ('2027-06-01', '2027-06-30')):
            with self.subTest(first=first):
                self.assertEqual(self.request_tool('period_report', {'from_date': first, 'to_date': last}).status_code, 400)

    def test_finished_periods_for_staff_and_customers(self):
        self.order(self.person, self.dxb, at(11, 5), '50.00', '50.00')
        rows = self.read('top_customers', {'period': 'last_month'})['items']
        self.assertEqual([(row['name'], row['total_spent']) for row in rows], [(self.person.name, '50.00')])
        self.assertEqual(self.read('staff_activity', {'period': 'last_month'})['orders_taken'], 1)
        self.assertEqual(self.read('staff_performance', {'period': 'last_month'})['items'][0]['orders_taken'], 1)

    @patch.dict('os.environ', ENV)
    @patch('assistant.chat.post_json')
    def test_an_empty_model_reply_is_asked_for_once_more(self, provider):
        provider.side_effect = [{'usage': USAGE, 'stop_reason': 'end_turn', 'content': []},
                                {'usage': USAGE, 'stop_reason': 'end_turn', 'content': [{'type': 'text', 'text': 'Here it is, Boss.'}]}]
        response = self.client.post(ROOT + 'chat/' + self.scope, {'question': 'Why were November sales low?'}, format='json')
        self.assertEqual(response.status_code, 200, response.data)
        self.assertEqual(response.data['data']['answer'], 'Here it is, Boss.')
        self.assertIn('period_report', provider.call_args_list[0].args[2]['system'])
        self.assertEqual(provider.call_args_list[1].args[2]['tool_choice'], {'type': 'none'})

    @patch.dict('os.environ', ENV)
    @patch('assistant.chat.post_json')
    def test_statement_is_answered_without_the_model(self, provider):
        response = self.client.post(ROOT + 'chat/' + self.scope, {
            'question': 'December statement', 'structured': True, 'plan_b': True, 'conversation_id': None}, format='json')
        self.assertEqual(response.status_code, 200, response.data)
        result = response.data['data']
        provider.assert_not_called()
        self.assertIn('AED 100.00', result['answer'])
        self.assertTrue(result['checked_data'])
        for block in result['blocks']:
            fields = {key: value for key, value in block.items() if key != 'type'}
            BLOCK_TYPES[block['type']](data=fields).is_valid(raise_exception=True)
        self.assertLessEqual(len(result['blocks']), 16)
        self.assertEqual(ConversationTurn.objects.get().question, 'December statement')
        self.assertEqual(ToolAudit.objects.last().name, 'period_report')


class PeriodWordsTests(SimpleTestCase):
    def test_plain_statement_requests(self):
        for question in ('December statement', 'Monthly statement', 'Sales in December', 'last month report',
                         'Give me the full statement for December 2026, please', 'കഴിഞ്ഞ മാസത്തെ റിപ്പോർട്ട്', 'dec sales'):
            with self.subTest(question=question):
                self.assertEqual(statement_period(question, NEW_YEAR), DECEMBER)
        self.assertEqual(statement_period('Yesterday report ', NEW_YEAR), (date(2026, 12, 31),) * 2)
        self.assertEqual(statement_period('monthly report', date(2027, 1, 20)), (NEW_YEAR, date(2027, 1, 20)))
        self.assertEqual(statement_period('last week report', NEW_YEAR), (date(2026, 12, 20), date(2026, 12, 26)))

    def test_other_questions_go_to_the_model(self):
        for question in ('Why were December sales low?', 'Compare December and November sales', 'How is this week doing?',
                         'December 5 to 10 report', 'Hello', 'May I see the unpaid orders', 'Who are our top customers?'):
            with self.subTest(question=question):
                self.assertIsNone(statement_period(question, NEW_YEAR))
        self.assertEqual(find_period('Why were December sales low?', NEW_YEAR)[:2], DECEMBER)
        self.assertIsNone(find_period('Compare December and November sales', NEW_YEAR))
