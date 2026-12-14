from unittest.mock import patch
from uuid import uuid4

from accounts.test_management import Base

from .config import AssistantUnavailable
from .models import Conversation

ROOT = '/api/owner/assistant/'
HISTORY = ROOT + 'conversations/'


class ConversationTests(Base):
    def setUp(self):
        super().setUp()
        self.as_owner()
        provider = patch('assistant.views.answer', side_effect=lambda *args, **kwargs: {
            'answer': 'Synthetic answer', 'charts': [], 'fact_proposals': [{'confirmation': 'temporary'}],
        })
        self.answer = provider.start()
        self.addCleanup(provider.stop)

    def chat(self, question, conversation=None, query='', expected=200, **extra):
        response = self.client.post(ROOT + 'chat/' + query, {
            'question': question, 'conversation_id': conversation, 'plan_b': True, **extra,
        }, format='json')
        self.assertEqual(response.status_code, expected, response.data)
        return response.data['data']

    def test_transcript_reopens_in_order_and_supplies_context(self):
        first = self.chat('Sales today?')
        other = self.chat('What needs attention?')
        continued = self.chat('Which branch?', first['conversation_id'],
                              history=[{'role': 'user', 'content': 'Do not use this'}])
        self.assertEqual(continued['conversation_id'], first['conversation_id'])
        self.assertEqual(self.answer.call_args.kwargs['history'], [
            {'role': 'user', 'content': 'Sales today?'},
            {'role': 'assistant', 'content': 'Synthetic answer'},
        ])
        listed = self.client.get(HISTORY).data['data']['items']
        self.assertEqual([row['id'] for row in listed], [first['conversation_id'], other['conversation_id']])
        self.assertEqual(listed[0]['title'], 'Sales today?')
        turns = self.client.get(HISTORY + first['conversation_id'] + '/').data['data']['turns']
        self.assertEqual([turn['question'] for turn in turns], ['Sales today?', 'Which branch?'])
        self.assertEqual(turns[0]['result']['data_source'], 'test')
        self.assertEqual(turns[0]['result']['fact_proposals'], [])
        self.assertEqual(first['fact_proposals'], [{'confirmation': 'temporary'}])

    def test_history_and_continuations_are_scoped_to_the_owner_and_branch(self):
        branch = f'?branch={self.dxb.pk}'
        identifier = self.chat('Dubai sales?', query=branch)['conversation_id']
        detail = HISTORY + identifier + '/'
        self.assertEqual(self.client.get(detail + branch).status_code, 200)
        for query in ('', f'?branch={self.shj.pk}'):
            self.assertEqual(self.client.get(detail + query).status_code, 404)
            self.assertEqual(self.client.get(HISTORY + query).data['data']['items'], [])
            self.chat('Follow up?', identifier, query=query, expected=404)

        self.client.force_authenticate(self.make_user(roles=[(self.owner_role, None)]))
        self.assertEqual(self.client.get(HISTORY + branch).data['data']['items'], [])
        self.assertEqual(self.client.get(detail + branch).status_code, 404)
        self.chat('Follow up?', identifier, query=branch, expected=404)

        self.client.force_authenticate(self.make_user('cashier@example.test', roles=[(self.cashier, self.dxb)]))
        self.assertEqual(self.client.get(HISTORY + branch).status_code, 403)
        self.assertEqual(self.client.get(detail + branch).status_code, 403)
        self.assertEqual(self.answer.call_count, 1)

    def test_failed_or_unknown_chat_does_not_create_history(self):
        self.chat('Unknown chat?', str(uuid4()), expected=404)
        self.answer.side_effect = AssistantUnavailable()
        self.chat('Try a new chat?', expected=503)
        self.assertFalse(Conversation.objects.exists())
