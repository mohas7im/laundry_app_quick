import json
import os
import re
import threading
from datetime import timedelta
from decimal import Decimal
from unittest.mock import patch

from django.core import mail
from django.db import connection
from django.test import TransactionTestCase, override_settings
from django.utils import timezone

from accounts.test_management import Base
from catalogue.models import PriceList
from customers.models import Customer
from orders.models import Order, OrderStatusHistory
from reports.test_owner import NOW, at

from .budget import VOICE_BUDGET_MESSAGE, reserve
from .chat import DEFAULT_DEEP_MODEL, DEFAULT_MODEL
from .config import DEFAULT_REALTIME_MODEL, SYSTEM, AssistantUnavailable
from .models import BusinessFact, ToolAudit, Usage, VoiceLease
from .onboarding import business_facts
from .tools import TOOLS, Scope
from .whats_new import NEWS, news_for

ROOT = '/api/owner/assistant/'
SAMPLE_MAILERS = {'default': {'BACKEND': 'django.core.mail.backends.locmem.EmailBackend'}}
ENV = {'ANTHROPIC_API_KEY': 'test-key', 'OPENAI_API_KEY': 'test-key',
       'ASSISTANT_VOICE_ENABLED': 'true', 'ASSISTANT_DAILY_USD': '3', 'ASSISTANT_MONTHLY_USD': '25',
       'ASSISTANT_VOICE_RESERVE_USD': '0.50', 'ASSISTANT_MODEL': 'claude-sonnet-5-5',
       'ASSISTANT_DEEP_MODEL': 'claude-opus-5-5', 'REALTIME_MODEL': 'gpt-realtime'}
USAGE = {'input_tokens': 500, 'output_tokens': 20}


class AssistantTests(Base):
    def setUp(self):
        super().setUp()
        for patcher in (patch('django.utils.timezone.now', return_value=NOW), patch.dict('os.environ', ENV)):
            patcher.start()
            self.addCleanup(patcher.stop)
        self.as_owner()
        self.price_list = PriceList.objects.create(name='Example')
        self.customer = Customer.objects.create(
            name='Synthetic Customer', phone='+971500001234', branch=self.dxb)
        Customer.objects.filter(pk=self.customer.pk).update(created_at=at(12, 1))

    def order(self, number, branch, total, paid):
        order = Order.objects.create(
            number=number, branch=branch, customer=self.customer, price_list=self.price_list, ready_by=at(12, 12),
            subtotal=total, total=total, vat_amount=0, paid_amount=paid, created_by=self.owner,
            status=Order.Status.READY, ready_at=at(12, 8),
        )
        Order.objects.filter(pk=order.pk).update(created_at=at(12, 7))
        return order

    def tool(self, name, args=None, query=''):
        return self.client.post(ROOT + 'tool/' + query, {'name': name, 'arguments': args or {}}, format='json')

    def result(self, response, expected=200):
        self.assertEqual(response.status_code, expected, response.data)
        return response.data['data']

    def test_aggregate_tools_match_boss_for_same_snapshot_scope(self):
        order = self.order('Synthetic-invoice', self.dxb, '115.00', '15.00')
        self.order('Synthetic-outside', self.shj, '999.00', '100.00')
        moved = OrderStatusHistory.objects.create(order=order, changed_by=self.owner, status=Order.Status.READY)
        OrderStatusHistory.objects.filter(pk=moved.pk).update(changed_at=at(12, 8))
        query = f'?branch={self.dxb.pk}'
        boss = self.result(self.client.get('/api/owner/dashboard/' + query))
        args = {'sales_summary': {'period': 'month'}, 'sales_trend': {'period': 'month', 'granularity': 'day'},
                'money_due': {'aging': True}, 'staff_activity': {'period': 'week'}}
        data = {}
        for name in (*args, 'customers_summary', 'orders_backlog', 'software_facts'):
            response = self.result(self.tool(name, args.get(name), query))
            self.assertEqual(response['coverage'], [self.dxb.name])
            self.assertEqual(response['as_of'], boss['as_of'])
            payload = json.dumps(response)
            for private in (self.customer.name, self.customer.phone, str(self.customer.pk),
                            order.number, str(order.pk), self.owner.email, self.shj.name):
                self.assertNotIn(private, payload)
            data[name] = response['data']

        self.assertEqual(data['sales_summary']['sales'], '115.00')
        for key, value in boss['periods']['month'].items():
            self.assertEqual(data['sales_summary'][key], value)
        self.assertEqual(data['sales_trend']['points'], boss['charts']['month'])
        self.assertEqual(data['money_due']['amount'], boss['receivables']['amount'])
        self.assertEqual(list(data['money_due']['aging'].values()), boss['receivables']['aging'])
        self.assertEqual(data['customers_summary']['served'], boss['periods']['month']['customers'])
        self.assertEqual(data['customers_summary']['returning'], boss['people']['returning'])
        self.assertEqual(data['customers_summary']['lapsed'], boss['customers']['lapsed'])
        self.assertEqual(data['orders_backlog']['ready'], boss['shop']['ready'])
        self.assertEqual(data['staff_activity']['marked_ready'], 1)
        self.assertEqual(ToolAudit.objects.filter(user=self.owner, scope=str(self.dxb.pk), outcome='ok').count(), 7)

    def test_welcome_uses_scoped_snapshot_and_recent_owner_topics(self):
        overdue = self.order('Synthetic-late', self.dxb, '435.00', '0.00')
        Order.objects.filter(pk=overdue.pk).update(status=Order.Status.RECEIVED, ready_by=NOW - timedelta(hours=1))
        self.order('Synthetic-outside', self.shj, '999.00', '0.00')
        previous = self.order('Synthetic-previous', self.dxb, '600.00', '600.00')
        Order.objects.filter(pk=previous.pk).update(created_at=at(12, 2, 7))
        scope = str(self.dxb.pk)
        self.tool('sales_summary', {'period': 'week'}, f'?branch={scope}')
        self.tool('money_due', query=f'?branch={self.shj.pk}')
        ToolAudit.objects.update(created_at=NOW - timedelta(minutes=1))

        response = self.client.get(ROOT + f'welcome/?branch={scope}')
        self.assertEqual(response['Cache-Control'], 'no-store')
        result = self.result(response)
        cards = result['suggestions']
        self.assertEqual(len(cards), 4)
        self.assertEqual(cards[0]['topic'], 'sales')
        self.assertEqual(cards[0]['detail'], 'Behind last week')
        self.assertIn('Picking up on sales', result['small_talk'])
        details = {entry['topic']: entry['detail'] for entry in cards}
        self.assertEqual(details['money'], 'AED 435.00')
        self.assertEqual(details['orders'], '1 late')
        self.assertNotIn('999.00', json.dumps(result))
        self.assertNotIn(self.customer.phone, json.dumps(result))

    def test_welcome_tells_what_is_new_for_three_weeks(self):
        released = NEWS[0]['date']
        for days, shown in ((-1, False), (0, True), (20, True), (21, False)):
            ids = [item['id'] for item in news_for(released + timedelta(days=days))]
            self.assertEqual(NEWS[0]['id'] in ids, shown, days)
        self.assertIn('news', self.result(self.client.get(ROOT + 'welcome/')))

    def test_welcome_varies_by_visit_date_and_handles_empty_scope(self):
        path = ROOT + f'welcome/?branch={self.shj.pk}'
        first = self.result(self.client.get(path))
        topics = [item['topic'] for item in first['suggestions']]
        self.assertCountEqual(topics, ['money', 'orders', 'sales', 'customers'])
        self.assertIn('No sales in either period', [item['detail'] for item in first['suggestions']])
        tomorrow = (timezone.localtime(NOW) + timedelta(days=1)).replace(hour=19)
        with patch('django.utils.timezone.now', return_value=tomorrow):
            second = self.result(self.client.get(path))
        self.assertEqual(second['greeting'], 'Good evening, Boss.')
        self.assertNotEqual(topics, [item['topic'] for item in second['suggestions']])
        sales_prompt = lambda result: next(item['prompt'] for item in result['suggestions'] if item['topic'] == 'sales')
        self.assertNotEqual(sales_prompt(first), sales_prompt(second))
        self.result(self.client.get(ROOT + 'welcome/?branch=missing'), 400)

    def test_unknown_tool_and_injected_scope_are_rejected(self):
        self.result(self.tool('customer_export'), 400)
        self.result(self.tool('sales_summary', {'period': 'month', 'branch': str(self.shj.pk)}), 400)
        self.result(self.tool('money_due', {'aging': 'true'}), 400)
        self.result(self.tool('orders_backlog', query='?branch=missing'), 400)
        self.assertSetEqual(set(ToolAudit.objects.values_list('name', flat=True)), {'unknown', 'sales_summary', 'money_due'})

    def test_staff_is_denied_even_with_branch_role(self):
        staff = self.make_user(roles=[(self.cashier, self.dxb)])
        self.client.force_authenticate(staff)
        for path in ('chat/', 'voice/', 'voice/usage/', 'tool/', 'facts/', 'facts/confirm/', 'ideas/', 'ideas/1/share/'):
            self.result(self.client.post(ROOT + path, {}, format='json'), 403)
        for name in (*TOOLS, 'business_facts', 'propose_business_fact', 'ask_claude_deep'):
            with self.subTest(tool=name):
                self.result(self.tool(name), 403)
        self.assertFalse(ToolAudit.objects.exists())
        self.result(self.client.get(ROOT + 'welcome/'), 403)
        self.result(self.client.get(ROOT + 'facts/'), 403)
        self.result(self.client.patch(ROOT + 'facts/1/', {}, format='json'), 403)

    @patch('assistant.chat.post_json')
    def test_chat_round_trip_and_token_meter(self, provider):
        self.order('Synthetic-order', self.dxb, '100.00', '0.00')
        provider.side_effect = [
            {'usage': USAGE, 'stop_reason': 'tool_use', 'content': [
                {'type': 'tool_use', 'id': 'test_call', 'name': 'money_due', 'input': {'aging': True}}]},
            {'usage': USAGE, 'stop_reason': 'end_turn', 'content': [{'type': 'text', 'text': 'AED 100.00 is due.'}]},
        ]
        result = self.result(self.client.post(ROOT + f'chat/?branch={self.dxb.pk}', {'question': 'Money due?'}))
        self.assertEqual(result['coverage'], [self.dxb.name])
        self.assertIn('100.00', result['answer'])
        payload = provider.call_args.args[2]
        self.assertEqual(payload['messages'][-1]['content'][0]['tool_use_id'], 'test_call')
        self.assertNotIn(self.customer.name, json.dumps(payload))
        self.assertEqual(list(Usage.objects.values_list('input_tokens', flat=True)), [500, 500])

    @patch('assistant.chat.post_json')
    def test_chat_keeps_clarification_and_proposes_fact_without_saving(self, provider):
        provider.side_effect = [
            {'usage': USAGE, 'stop_reason': 'tool_use', 'content': [{
                'type': 'tool_use', 'id': 'fact_tool', 'name': 'propose_business_fact',
                'input': {'key': f'Rent ({self.dxb.code})', 'value': 'AED 8,000.00 monthly'},
            }]},
            {'usage': USAGE, 'stop_reason': 'end_turn', 'content': [{'type': 'text', 'text': 'Confirm in Facts, Boss.'}]},
        ]
        history = [{'role': 'user', 'content': 'I want to record rent.'},
                   {'role': 'assistant', 'content': f'How much per month for {self.dxb.name}, Boss?'}]
        result = self.result(self.client.post(ROOT + f'chat/?branch={self.dxb.pk}', {
            'question': 'AED 8,000.00 per month', 'history': history, 'structured': True,
        }, format='json'))
        self.assertEqual(provider.call_args_list[0].args[2]['messages'][:2], history)
        self.assertIn('You are in chat.', provider.call_args.args[2]['system'])
        proposal, = result['fact_proposals']
        self.assertFalse(BusinessFact.objects.exists())
        self.assertNotIn(proposal['confirmation'], json.dumps(provider.call_args.args[2]))
        key = proposal['key']
        self.assertIn(key, business_facts(Scope(self.dxb.pk))['missing'])
        body = {'confirmation': proposal['confirmation']}
        for _ in range(2):
            saved = self.result(self.client.post(ROOT + 'facts/confirm/', body))
        self.assertEqual(saved['source'], 'owner')
        self.assertEqual(saved['effective_date'], timezone.localdate().isoformat())
        self.assertEqual(saved['history'], [])
        self.assertIn(key, business_facts(Scope(self.dxb.pk))['saved'])
        self.assertNotIn(key, business_facts(Scope(self.shj.pk))['saved'])

    def test_prompt_includes_the_ten_manual_tone_scenarios(self):
        scenarios = re.findall(r'^### \d+\..+\((chat|voice)\)$', SYSTEM, re.MULTILINE)
        self.assertEqual(scenarios.count('chat'), 5)
        self.assertEqual(scenarios.count('voice'), 5)

    @patch('assistant.chat.post_json')
    def test_structured_shortcut_checks_data_and_keeps_verified_chart(self, provider):
        blocks = [
            {'type': 'alert', 'tone': 'summary', 'text': 'Nice one, Boss!'},
            {'type': 'action_buttons', 'items': ['sales_report']},
            {'type': 'follow_up_questions', 'items': ['How did we do yesterday?']},
        ]
        provider.return_value = {'usage': USAGE, 'content': [{'type': 'text',
            'text': 'Nice one, Boss!\n---ASSISTANT-BLOCKS---\n' + json.dumps(blocks)}]}
        result = self.result(self.client.post(ROOT + 'chat/', {
            'question': 'Sales?', 'quick': 'sales', 'structured': True,
        }, format='json'))
        self.assertTrue(result['checked_data'])
        self.assertEqual(result['answer'], 'Nice one, Boss!')
        self.assertEqual(result['blocks'], blocks)
        self.assertEqual(len(result['charts']), 1)

    @patch('assistant.chat.post_json')
    def test_structured_chat_keeps_small_talk_plain(self, provider):
        text = 'Good morning, Boss! How are you holding up?'
        blocks = [{'type': 'alert', 'tone': 'summary', 'text': text}]
        provider.return_value = {'usage': USAGE, 'content': [{'type': 'text',
            'text': text + '\n---ASSISTANT-BLOCKS---\n' + json.dumps(blocks)}]}
        result = self.result(self.client.post(ROOT + 'chat/', {
            'question': 'Morning!', 'structured': True,
        }, format='json'))
        self.assertFalse(result['checked_data'])
        self.assertEqual(result['blocks'], [])
        self.assertEqual(result['answer'], text)

    @patch('assistant.chat.post_json')
    def test_structured_chat_falls_back_on_invalid_actions(self, provider):
        text = 'Here are the collections to check, Boss.'
        blocks = [{'type': 'action_buttons', 'items': ['unknown_action']}]
        provider.return_value = {'usage': USAGE, 'content': [{'type': 'text',
            'text': text + '\n---ASSISTANT-BLOCKS---\n' + json.dumps(blocks)}]}
        result = self.result(self.client.post(ROOT + 'chat/', {
            'question': 'Money due?', 'quick': 'money', 'structured': True,
        }, format='json'))
        self.assertTrue(result['checked_data'])
        self.assertEqual(result['blocks'], [])
        self.assertEqual(result['answer'], text)

    @patch('assistant.chat.post_json')
    def test_quick_sales_includes_verified_chart(self, provider):
        provider.return_value = {'usage': USAGE, 'stop_reason': 'end_turn', 'content': [{'type': 'text', 'text': 'Sales.'}]}
        data = self.result(self.client.post(ROOT + 'chat/', {'question': 'Sales?', 'quick': 'sales'}))
        self.assertEqual(len(data['charts'][0]['data']['points']), 7)
        self.assertEqual(provider.call_args.args[2]['tool_choice']['type'], 'auto')

    @patch('assistant.chat.post_json')
    def test_empty_chat_settings_use_defaults_and_today_shortcut(self, provider):
        order = self.order('Synthetic-today-sale', self.dxb, '100.00', '0.00')
        Order.objects.filter(pk=order.pk).update(created_at=NOW - timedelta(hours=1))
        provider.return_value = {'usage': USAGE, 'content': [{'type': 'text', 'text': 'Sales.'}]}
        names = ('ASSISTANT_MODEL', 'ASSISTANT_DEEP_MODEL', 'ASSISTANT_DAILY_USD', 'ASSISTANT_MONTHLY_USD')
        with patch.dict('os.environ', dict.fromkeys(names, '')):
            for deep, model in ((False, DEFAULT_MODEL), (True, DEFAULT_DEEP_MODEL)):
                data = self.result(self.client.post(ROOT + 'chat/', {
                    'question': 'Sales today?', 'quick': 'sales_today', 'deep': deep,
                }, format='json'))
                self.assertEqual(provider.call_args.args[2]['model'], model)
                chart = data['charts'][0]['data']
                self.assertEqual((chart['period'], chart['granularity']), ('today', 'hour'))
                self.assertEqual(chart['points'][0]['sales'], '100.00')

    @patch('assistant.realtime.post', return_value=b'v=0 test answer')
    @patch('assistant.realtime.post_json', return_value={'value': 'test-secret'})
    def test_empty_voice_settings_use_defaults_when_voice_is_enabled(self, mint, connect):
        settings = {'REALTIME_MODEL': '', 'ASSISTANT_VOICE_RESERVE_USD': ''}
        with patch.dict('os.environ', settings):
            self.result(self.client.post(ROOT + 'voice/', {'sdp': 'v=0 synthetic SDP offer'}))
        self.assertEqual(mint.call_args.args[2]['session']['model'], DEFAULT_REALTIME_MODEL)
        self.assertEqual(VoiceLease.objects.get().reserved_usd, Decimal('0.50'))
        connect.assert_called_once()

    @patch('assistant.realtime.post_json')
    def test_voice_is_off_by_default(self, provider):
        with patch.dict('os.environ'):
            os.environ.pop('ASSISTANT_VOICE_ENABLED', None)
            self.result(self.client.post(ROOT + 'voice/', {'sdp': 'v=0 synthetic SDP offer'}), 503)
            lease = '00000000-0000-4000-8000-000000000001'
            self.result(self.client.post(ROOT + 'tool/', {
                'lease': lease, 'name': 'orders_backlog', 'arguments': {},
            }, format='json'), 503)
            self.result(self.client.post(ROOT + 'voice/usage/', {
                'lease': lease, 'response_id': 'example_response', 'input_tokens': 0, 'output_tokens': 0,
            }), 503)
        provider.assert_not_called()
        self.assertFalse(VoiceLease.objects.exists())

    @patch('assistant.chat.post_json')
    def test_chat_caps_and_unconfigured_keys(self, provider):
        with patch.dict('os.environ', {'ASSISTANT_DAILY_USD': '0'}):
            self.result(self.client.post(ROOT + 'chat/', {'question': 'Sales?'}), 429)
        with patch.dict('os.environ', {'ASSISTANT_MONTHLY_USD': '0'}):
            self.result(self.client.post(ROOT + 'chat/', {'question': 'Sales?'}), 429)
        with patch.dict('os.environ', {'ANTHROPIC_API_KEY': ''}):
            self.result(self.client.post(ROOT + 'chat/', {'question': 'Sales?'}), 503)
        provider.assert_not_called()

    @patch('assistant.realtime.post', return_value=b'v=0\r\ntest answer')
    @patch('assistant.realtime.post_json', return_value={'value': 'ephemeral-test-secret'})
    def test_voice_scope_budget_and_idempotent_usage(self, mint, connect):
        self.order('Synthetic-voice-order', self.dxb, '100.00', '0.00')
        body = {'sdp': 'v=0\r\nsynthetic SDP offer\r\n'}
        url = ROOT + f'voice/?branch={self.dxb.pk}'
        with patch.dict('os.environ', {'ASSISTANT_MONTHLY_USD': '0.50'}):
            data = self.result(self.client.post(url, body))
            self.result(self.client.post(url, body), 429)
        mint.assert_called_once()
        session = mint.call_args.args[2]['session']
        self.assertIn('natural rhythm', session['instructions'])
        self.assertIn('no emojis', session['instructions'])
        self.assertTrue({'ask_claude_deep', 'business_facts', 'propose_business_fact'} <=
                        {tool['name'] for tool in session['tools']})
        self.assertEqual(connect.call_args.args[1]['Authorization'], 'Bearer ephemeral-test-secret')
        self.assertNotIn('ephemeral-test-secret', json.dumps(data, default=str))
        lease = str(data['lease'])
        scoped = self.result(self.client.post(ROOT + f'tool/?branch={self.shj.pk}', {
            'lease': lease, 'name': 'orders_backlog', 'arguments': {},
        }, format='json'))
        self.assertEqual(scoped['coverage'], [self.dxb.name])
        key = f'Rent ({self.dxb.code})'
        def propose(value):
            return self.result(self.client.post(ROOT + 'tool/', {
                'lease': lease, 'name': 'propose_business_fact', 'arguments': {'key': key, 'value': value},
            }, format='json'))['confirmation']

        original = propose('AED 8,000.00 monthly')
        self.assertFalse(BusinessFact.objects.exists())
        self.result(self.client.post(ROOT + 'facts/confirm/', {'confirmation': original}))
        update = propose('AED 8,500.00 monthly')
        stale = propose('AED 8,250.00 monthly')
        updated = self.result(self.client.post(ROOT + 'facts/confirm/', {'confirmation': update}))
        self.assertEqual(updated['history'][0]['value'], 'AED 8,000.00 monthly')
        self.result(self.client.post(ROOT + 'facts/confirm/', {'confirmation': stale}), 400)
        usage = {'lease': lease, 'response_id': 'resp_123', **USAGE}
        for _ in range(2):
            self.result(self.client.post(ROOT + 'voice/usage/', usage))
        row = Usage.objects.get(pk=lease)
        self.assertEqual((row.input_tokens, row.output_tokens, row.usd), (500, 20, Decimal('0.01728')))
        outsider = self.make_user(roles=[(self.owner_role, None)])
        self.client.force_authenticate(outsider)
        self.result(self.client.post(ROOT + 'voice/usage/', usage), 404)
        self.result(self.client.post(ROOT + 'facts/confirm/', {'confirmation': update}), 400)
        self.as_owner()
        with patch('django.utils.timezone.now', return_value=NOW + timedelta(minutes=3)):
            self.result(self.client.post(ROOT + 'voice/usage/', usage), 404)

    @patch('assistant.chat.post_json')
    def test_coverage_lists_only_branches_with_local_orders(self, provider):
        self.order('Synthetic-coverage-order', self.dxb, '100.00', '0.00')
        provider.return_value = {'usage': USAGE, 'content': [{'type': 'text', 'text': 'Sales.'}]}
        result = self.result(self.client.post(ROOT + 'chat/', {'question': 'Sales?'}))
        self.assertEqual(result['coverage'], [self.dxb.name])
        self.assertEqual(result['coverage_note'], 'Data from this software only.')
        self.assertNotIn(self.shj.name, provider.call_args.args[2]['system'])
        scoped = self.result(self.tool('orders_backlog', query=f'?branch={self.shj.pk}'))
        self.assertEqual(scoped['coverage'], [])

    @patch('assistant.chat.post_json')
    def test_claude_55_effort_and_published_rates(self, provider):
        provider.return_value = {'usage': USAGE, 'content': [{'type': 'text', 'text': 'Sales.'}]}
        for deep, model, effort, usd in (
            (False, 'claude-sonnet-5-5', 'low', '0.0012'),
            (True, 'claude-opus-5-5', 'medium', '0.0024'),
        ):
            with self.subTest(model=model):
                self.result(self.client.post(ROOT + 'chat/', {'question': 'Sales?', 'deep': deep}, format='json'))
                payload = provider.call_args.args[2]
                self.assertEqual(payload['model'], model)
                self.assertEqual(payload['output_config'], {'effort': effort})
                self.assertEqual(Usage.objects.get(model=model).usd, Decimal(usd))

    @patch('assistant.realtime.post', return_value=b'v=0\r\ntest answer')
    @patch('assistant.realtime.post_json', return_value={'value': 'ephemeral-test-secret'})
    def test_voice_overage_is_recorded_and_blocks_tools_and_new_sessions(self, mint, connect):
        sdp = {'sdp': 'v=0\r\nsynthetic SDP offer\r\n'}
        with patch.dict('os.environ', {'REALTIME_MODEL': 'gpt-realtime-2.1', 'ASSISTANT_VOICE_RESERVE_USD': '0.005'}):
            session = self.result(self.client.post(ROOT + 'voice/', sdp))
            lease = VoiceLease.objects.get(pk=session['lease'])
            self.assertEqual(lease.reserved_usd, Decimal('0.005'))
            report = {
                'lease': str(lease.pk), 'response_id': 'resp_mixed', **USAGE,
                'input_audio_tokens': 100, 'output_audio_tokens': 10,
                'cached_text_tokens': 100, 'cached_audio_tokens': 50,
            }
            self.result(self.client.post(ROOT + 'voice/usage/', {**report, 'cached_audio_tokens': 101}), 400)
            self.result(self.client.post(ROOT + 'voice/usage/', report))
            lease.usage.refresh_from_db()
            self.assertEqual(lease.usage.usd, Decimal('0.00374'))

            with patch.dict('os.environ', {'ASSISTANT_DAILY_USD': '0.009'}):
                self.result(self.client.post(ROOT + 'voice/', sdp), 429)
            self.result(self.client.post(ROOT + 'tool/', {
                'lease': str(lease.pk), 'name': 'orders_backlog', 'arguments': {},
            }, format='json'))

            # The live lease keeps its original threshold and uses its original model's rates.
            with patch.dict('os.environ', {'REALTIME_MODEL': 'gpt-realtime', 'ASSISTANT_VOICE_RESERVE_USD': '0.50'}):
                overage = {**report, 'response_id': 'resp_over', 'input_audio_tokens': 400, 'cached_text_tokens': 0}
                for _ in range(2):
                    response = self.client.post(ROOT + 'voice/usage/', overage)
                    self.result(response, 429)
                    self.assertEqual(response.data['message'], VOICE_BUDGET_MESSAGE)
                response = self.client.post(ROOT + 'tool/', {
                    'lease': str(lease.pk), 'name': 'orders_backlog', 'arguments': {},
                }, format='json')
                self.result(response, 429)
                self.assertEqual(response.data['message'], VOICE_BUDGET_MESSAGE)

            lease.refresh_from_db()
            self.assertEqual(lease.tool_calls, 1)
            self.assertEqual((lease.usage.input_tokens, lease.usage.output_tokens, lease.usage.usd),
                             (1000, 40, Decimal('0.01624')))
            for cap in ('ASSISTANT_DAILY_USD', 'ASSISTANT_MONTHLY_USD'):
                with self.subTest(cap=cap), patch.dict('os.environ', {cap: '0.020'}):
                    self.result(self.client.post(ROOT + 'voice/', sdp), 429)
            mint.assert_called_once()
            connect.assert_called_once()

    def test_expired_voice_reservation_releases_unused_budget(self):
        usage = reserve(self.owner, 'gpt-realtime', Decimal('0.50'))
        lease = VoiceLease.objects.create(usage=usage, expires_at=NOW + timedelta(minutes=2))
        report = {'lease': str(lease.pk), 'response_id': 'resp_short', **USAGE}
        self.result(self.client.post(ROOT + 'voice/usage/', report))
        with patch.dict('os.environ', {'ASSISTANT_DAILY_USD': '0.60'}):
            with self.assertRaises(AssistantUnavailable):
                reserve(self.owner, 'test-model', Decimal('0.50'))
            with patch('django.utils.timezone.now', return_value=NOW + timedelta(minutes=3)):
                reserve(self.owner, 'test-model', Decimal('0.50'))

    @patch('assistant.views.answer', return_value={})
    @patch('assistant.views.run_tool', return_value={})
    def test_chat_and_tool_throttle_by_owner_and_endpoint(self, run_tool, answer):
        for _ in range(10):
            self.result(self.client.post(ROOT + 'chat/', {'question': 'Sales?'}))
        self.result(self.client.post(ROOT + 'chat/', {'question': 'Sales?'}), 429)
        self.assertEqual(answer.call_count, 10)

        for _ in range(60):
            self.result(self.tool('orders_backlog'))
        self.result(self.tool('orders_backlog'), 429)
        self.assertEqual(run_tool.call_count, 60)

        self.client.force_authenticate(self.make_user(roles=[(self.owner_role, None)]))
        self.result(self.client.post(ROOT + 'chat/', {'question': 'Sales?'}))
        self.result(self.tool('orders_backlog'))

    @override_settings(MAILERS=SAMPLE_MAILERS)
    @patch.dict('os.environ', {'SALMAN_EMAIL': 'reviewer@example.test'})
    def test_share_limit_blocks_email_until_window_rolls(self):
        ids = [self.result(self.client.post(ROOT + 'ideas/', {
            'title': f'Signage {index}', 'problem': 'Hard to see', 'proposal': 'Replace sign',
            'acceptance_criteria': 'Readable near the entrance',
        }), 201)['id'] for index in range(11)]
        for idea_id in ids[:10]:
            self.result(self.client.post(ROOT + f'ideas/{idea_id}/share/'))
        url = ROOT + f'ideas/{ids[-1]}/share/'
        response = self.client.post(url)
        self.result(response, 429)
        self.assertEqual(response['Retry-After'], '86400')
        self.assertEqual(len(mail.outbox), 10)
        with patch('django.utils.timezone.now', return_value=NOW + timedelta(days=1)):
            self.result(self.client.post(url))
        self.assertEqual(len(mail.outbox), 11)

    @override_settings(MAILERS=SAMPLE_MAILERS)
    def test_fact_history_and_idea_share(self):
        fact = self.result(self.client.post(ROOT + 'facts/', {
            'key': 'Pressing goal', 'value': '20', 'source': 'Owner', 'effective_date': '2026-12-01',
        }), 201)
        updated = self.result(self.client.patch(ROOT + f'facts/{fact["id"]}/', {'value': '30'}))
        self.assertEqual(updated['history'][0]['value'], '20')
        idea = self.result(self.client.post(ROOT + 'ideas/', {
            'title': 'Review signage', 'problem': 'Hard to see', 'proposal': 'Replace sign',
            'acceptance_criteria': 'Readable near the entrance',
        }), 201)
        with patch.dict('os.environ', {'SALMAN_EMAIL': 'reviewer@example.test'}):
            for _ in range(2):
                result = self.result(self.client.post(ROOT + f'ideas/{idea["id"]}/share/'))
                self.assertEqual(result['status'], 'shared')
        self.assertEqual(len(mail.outbox), 1)
        self.assertEqual(mail.outbox[0].to, ['reviewer@example.test'])

    @override_settings(MAILERS=SAMPLE_MAILERS)
    def test_idea_share_uses_salman_default_when_env_is_absent(self):
        idea = self.result(self.client.post(ROOT + 'ideas/', {
            'title': 'Signage', 'problem': 'Hard to see', 'proposal': 'Replace sign',
            'acceptance_criteria': 'Readable from the entrance',
        }), 201)
        with patch.dict('os.environ', {'SALMAN_EMAIL': ''}):
            self.result(self.client.post(ROOT + f'ideas/{idea["id"]}/share/'))
        self.assertEqual(mail.outbox[0].to, ['salmaanfariz00@gmail.com'])


class BudgetConcurrencyTests(TransactionTestCase):
    serialized_rollback = True  # Preserve migration data for the other PostgreSQL locking tests.

    def test_two_workers_cannot_spend_the_same_budget(self):
        barrier = threading.Barrier(2)
        outcomes = []

        def admit():
            try:
                barrier.wait(timeout=5)
                reserve(None, 'test-model', Decimal('0.50'))
                outcomes.append('admitted')
            except AssistantUnavailable:
                outcomes.append('denied')
            finally:
                connection.close()

        with patch.dict('os.environ', {'ASSISTANT_DAILY_USD': '0.50', 'ASSISTANT_MONTHLY_USD': '25'}):
            workers = [threading.Thread(target=admit) for _ in range(2)]
            for worker in workers:
                worker.start()
            for worker in workers:
                worker.join(timeout=10)
        self.assertCountEqual(outcomes, ['admitted', 'denied'])
