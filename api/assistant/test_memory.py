import json
from unittest.mock import patch

from django.utils import timezone

from accounts.test_management import Base

from .chat import DEFAULT_DEEP_MODEL, DEFAULT_MEMORY_MODEL, DEFAULT_MODEL
from .memory import SUMMARY_LIMIT, memory_summary, parse_candidates, parse_extraction, remember
from .models import BossMemory
from .providers import ModelRejected

ROOT = '/api/owner/assistant/'
NOTE = {'kind': 'correction', 'text': 'Use the same weekday for sales comparisons.', 'topic': 'sales'}
TAUGHT = {'kind': 'taught', 'text': 'Regulars usually collect after evening prayers.', 'topic': 'customers'}
USAGE = {'input_tokens': 500, 'output_tokens': 20}
REPLY = {'usage': USAGE, 'content': [{'type': 'text', 'text': 'Thanks, Boss.'}]}


class BossMemoryTests(Base):
    def test_candidate_validation_and_extraction_scores(self):
        bad = {'kind': 'taught', 'text': 'The password is example.', 'topic': ''}
        self.assertEqual(parse_candidates({'mood': 'happy', 'items': [NOTE, bad, 'bad']}), ('happy', [NOTE]))
        self.assertEqual(parse_candidates(None), ('neutral', []))
        self.assertEqual(parse_extraction('[true, 140, 85]', 3), [0, 0, 85])
        self.assertEqual(parse_extraction('invalid', 3), [])

    def test_dedupe_and_summary_budget(self):
        now = timezone.now()
        remember(self.owner, now, [NOTE], [80])
        remember(self.owner, now, [{**NOTE, 'text': NOTE['text'].upper().rstrip('.')}], [90])
        row = BossMemory.objects.get(owner=self.owner)
        self.assertEqual(row.text, NOTE['text'])
        self.assertEqual(row.confidence, 90)
        for index in range(12):
            remember(self.owner, now, [{**NOTE, 'kind': 'interest', 'text': 'غ' * 100 + str(index)}], [80])
        summary = memory_summary(self.owner)
        self.assertIn(NOTE['text'], summary)
        self.assertLessEqual(len(summary.encode()), SUMMARY_LIMIT)

    def test_permissions_confirm_edit_and_delete(self):
        remember(self.owner, timezone.now(), [TAUGHT], [85])
        row = BossMemory.objects.get()
        detail = ROOT + f'memory/{row.pk}/'
        staff = self.make_user(roles=[(self.cashier, self.dxb)])
        other = self.make_user(email='other@example.test', roles=[(self.owner_role, None)])
        self.client.force_authenticate(staff)
        self.assertEqual(self.client.get(ROOT + 'memory/').status_code, 403)
        self.assertEqual(self.client.delete(detail).status_code, 403)
        self.client.force_authenticate(other)
        self.assertEqual(self.client.get(ROOT + 'memory/').data['data']['items'], [])
        self.assertEqual(self.client.patch(detail, {'active': True}).status_code, 404)
        self.assertEqual(self.client.delete(detail).status_code, 404)
        self.as_owner()
        self.assertNotIn(TAUGHT['text'], memory_summary(self.owner))
        self.assertEqual(self.client.patch(detail, {'text': 'Our code is a password.'}).status_code, 400)
        revised = 'Regulars prefer evening collection.'
        result = self.client.patch(detail, {'active': True, 'text': revised})
        self.assertEqual(result.status_code, 200, result.data)
        self.assertIn(revised, memory_summary(self.owner))
        self.assertEqual(result.data['data']['history'][0]['text'], TAUGHT['text'])
        self.assertEqual(self.client.delete(detail).status_code, 200)
        self.assertFalse(BossMemory.objects.exists())

    @patch.dict('os.environ', {'ANTHROPIC_API_KEY': 'unit-test', 'ASSISTANT_MEMORY_MODEL': ''})
    @patch('assistant.chat.post_json')
    def test_chat_injects_memory_and_limits_haiku_input(self, provider):
        self.as_owner()
        remember(self.owner, timezone.now(), [NOTE], [80])
        provider.side_effect = [
            {'usage': USAGE, 'stop_reason': 'tool_use', 'content': [{
                'type': 'tool_use', 'id': 'sample', 'name': 'notice_owner_preferences',
                'input': {'items': [TAUGHT], 'mood': 'happy'},
            }]},
            REPLY,
            {'usage': USAGE, 'content': [{'type': 'text', 'text': '[80]'}]},
        ]
        result = self.client.post(ROOT + 'chat/', {'question': 'Here is a new detail.', 'plan_b': True}, format='json')
        self.assertEqual(result.status_code, 200, result.data)
        self.assertEqual(result.data['data']['mood'], 'happy')
        self.assertTrue(result.data['data']['memory_pending'])
        first, _, extraction = [call.args[2] for call in provider.call_args_list]
        self.assertIn(NOTE['text'], first['system'])
        self.assertEqual(extraction['model'], DEFAULT_MEMORY_MODEL)
        self.assertEqual(json.loads(extraction['messages'][0]['content']), [['taught', 'customers']])
        self.assertFalse(BossMemory.objects.get(text=TAUGHT['text']).active)

    @patch.dict('os.environ', {'ANTHROPIC_API_KEY': 'unit-test', 'ASSISTANT_DEEP_MODEL': ''})
    @patch('assistant.chat.post_json')
    def test_deep_model_falls_back_when_rejected(self, provider):
        self.as_owner()
        provider.side_effect = [ModelRejected(), REPLY]
        response = self.client.post(ROOT + 'chat/', {'question': 'What is our strategy?', 'deep': True})
        self.assertEqual(response.status_code, 200, response.data)
        payloads = [call.args[2] for call in provider.call_args_list]
        self.assertEqual([p['model'] for p in payloads], [DEFAULT_DEEP_MODEL, DEFAULT_MODEL])
        self.assertEqual(payloads[0]['output_config'], {'effort': 'medium'})
        self.assertTrue(payloads[0]['tools'])
