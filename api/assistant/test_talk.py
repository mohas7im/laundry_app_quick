import json
from unittest.mock import patch

from django.test import SimpleTestCase

from accounts.test_management import Base
from catalogue.models import PriceList
from customers.models import Customer
from orders.models import Order
from reports.test_owner import NOW, at

from .models import ConversationTurn, Usage
from .response_blocks import DIVIDER
from .talk import FOOTER, speakable
from .tests import ENV, ROOT

TALK = {**ENV, 'ASSISTANT_TALK_ENABLED': 'true', 'VOICE_URL': 'http://voice.test'}

def stream(*blocks, stop='end_turn'):
    yield {'type': 'message_start', 'message': {'usage': {'input_tokens': 500, 'output_tokens': 1}}}
    for index, block in enumerate(blocks):
        if isinstance(block, str):
            yield {'type': 'content_block_start', 'index': index, 'content_block': {'type': 'text', 'text': ''}}
            for at_ in range(0, len(block), 7):
                yield {'type': 'content_block_delta', 'index': index, 'delta': {'type': 'text_delta', 'text': block[at_:at_ + 7]}}
        else:
            name, arguments = block
            yield {'type': 'content_block_start', 'index': index,
                   'content_block': {'type': 'tool_use', 'id': 'call-1', 'name': name, 'input': {}}}
            yield {'type': 'content_block_delta', 'index': index,
                   'delta': {'type': 'input_json_delta', 'partial_json': json.dumps(arguments)}}
    yield {'type': 'message_delta', 'delta': {'stop_reason': stop}, 'usage': {'output_tokens': 20}}


class FooterTests(SimpleTestCase):
    def test_a_source_line_is_not_spoken(self):
        self.assertEqual(FOOTER.sub('', 'All good, Boss.\n\nSource: one branch, live data.'), 'All good, Boss.')
        self.assertEqual(FOOTER.sub('', 'Sales: 20 dirhams.\nWell done.'), 'Sales: 20 dirhams.\nWell done.')


@patch.dict('os.environ', TALK)
class TalkTests(Base):
    def setUp(self):
        super().setUp()
        clock = patch('django.utils.timezone.now', return_value=NOW)
        clock.start()
        self.addCleanup(clock.stop)
        self.as_owner()
        self.staff = self.make_user(roles=[(self.cashier, self.dxb)])
        self.scope = f'?branch={self.dxb.pk}'
        order = Order.objects.create(
            number='T-1', branch=self.dxb, price_list=PriceList.objects.create(name='List'), created_by=self.staff,
            customer=Customer.objects.create(name='Synthetic', phone='+971000000101', branch=self.dxb),
            subtotal='100.00', total='100.00', paid_amount='20.00', vat_amount='0.00', ready_by=at(12, 7))
        Order.objects.filter(pk=order.pk).update(created_at=at(12, 7))

    def ask(self, **data):
        response = self.client.post(ROOT + 'chat/stream/' + self.scope, {
            'structured': True, 'plan_b': True, 'conversation_id': None, **data}, format='json')
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response['Cache-Control'], 'no-store')
        body = b''.join(response.streaming_content).decode()
        return [json.loads(line[5:]) for line in body.splitlines() if line.startswith('data:')]

    @patch('assistant.chat.post_events')
    def test_words_arrive_first_and_blocks_stay_hidden(self, provider):
        blocks = [{'type': 'alert', 'tone': 'success', 'text': 'Good week'}]
        provider.side_effect = [
            stream('Let me look.', ('money_due', {'aging': False}), stop='tool_use'),
            stream('You are owed AED 80.00, Boss.' + DIVIDER + '\n' + json.dumps(blocks))]
        events = self.ask(question='How much money is due?')
        self.assertIn({'reset': True}, events)
        after = events[events.index({'reset': True}) + 1:]
        self.assertEqual(''.join(event.get('text', '') for event in after), 'You are owed AED 80.00, Boss.')
        result = events[-1]['result']
        self.assertEqual((result['answer'], result['blocks'], result['mood']), ('You are owed AED 80.00, Boss.', blocks, 'happy'))
        self.assertEqual(provider.call_args.args[2]['model'], 'claude-sonnet-5-5')
        self.assertEqual(str(ConversationTurn.objects.get().conversation_id), result['conversation_id'])
        self.assertEqual(set(Usage.objects.values_list('input_tokens', 'output_tokens')), {(500, 20)})

    @patch.dict('os.environ', {'ASSISTANT_MODEL': 'claude-opus-5-5'})
    @patch('assistant.chat.post_events')
    def test_advice_goes_to_the_stronger_model_and_talk_stays_short(self, provider):
        provider.side_effect = lambda *args: stream('Good question, Boss.')
        self.ask(question='Why was last week slow?')
        self.assertEqual(provider.call_args.args[2]['model'], 'claude-opus-5-5')
        self.ask(question='Why was last week slow?', talk=True)
        payload = provider.call_args.args[2]
        self.assertEqual((payload['model'], payload['max_tokens']), ('claude-sonnet-5-5', 400))
        self.assertIn('talking aloud', payload['system'])
        self.assertNotIn(DIVIDER.strip(), payload['system'])

    @patch('assistant.chat.post_events')
    def test_thinking_goes_back_unchanged(self, provider):
        def thinks():
            yield from stream(('money_due', {'aging': False}), stop='tool_use')
            yield {'type': 'content_block_start', 'index': 5, 'content_block': {'type': 'thinking', 'thinking': '', 'signature': ''}}
            for delta in ({'type': 'thinking_delta', 'thinking': 'Look '}, {'type': 'thinking_delta', 'thinking': 'first.'},
                          {'type': 'signature_delta', 'signature': 'signed'}):
                yield {'type': 'content_block_delta', 'index': 5, 'delta': delta}
        provider.side_effect = [thinks(), stream('Here is my advice, Boss.')]
        self.ask(question='Why was last week slow?')
        self.assertIn({'type': 'thinking', 'thinking': 'Look first.', 'signature': 'signed'},
                      provider.call_args.args[2]['messages'][-2]['content'])

    @patch('assistant.chat.post_events')
    def test_spoken_statement_needs_no_model(self, provider):
        event, = self.ask(question='December statement', talk=True)
        provider.assert_not_called()
        self.assertTrue(event['result']['answer'].endswith('Shall I tell you who still has to pay?'))
        self.assertTrue(event['result']['blocks'])

    @patch('assistant.chat.post_events')
    def test_malayalam_question_gets_a_malayalam_answer(self, provider):
        provider.side_effect = lambda *args: stream('നന്നായി പോകുന്നു, ബോസ്.')
        self.ask(question='ഡിസംബർ റിപ്പോർട്ട്', talk=True)
        payload = provider.call_args.args[2]
        self.assertIn('Malayalam letters only', payload['system'])
        self.assertEqual(payload['max_tokens'], 1200)

    @patch('assistant.chat.post_events', side_effect=OSError)
    def test_a_failure_is_told_in_the_stream(self, provider):
        self.assertIn('error', self.ask(question='How much money is due?')[-1])

    @patch('assistant.talk.post')
    def test_hear_and_say(self, service):
        service.return_value = b'{"text": " December statement "}'
        response = self.client.post(ROOT + 'talk/hear/', b'RIFF....WAVE', content_type='audio/wav')
        self.assertEqual(response.data['data'], {'text': 'December statement'})
        self.assertEqual(self.client.post(ROOT + 'talk/hear/', b'nope', content_type='audio/wav').status_code, 400)
        service.return_value = b'mp3'
        response = self.client.post(ROOT + 'talk/say/', {'text': '**AED 1,908.05** is due \U0001F389'}, format='json')
        self.assertEqual((response.content, response['Content-Type']), (b'mp3', 'audio/mpeg'))
        self.assertEqual(json.loads(service.call_args.args[2])['text'], '1,908 dirhams is due')
        with patch.dict('os.environ', {'ASSISTANT_TALK_ENABLED': 'false'}):
            self.assertEqual(self.client.post(ROOT + 'talk/say/', {'text': 'Hi'}, format='json').status_code, 503)
        self.client.force_authenticate(self.staff)
        for path in ('talk/say/', 'chat/stream/'):
            self.assertEqual(self.client.post(ROOT + path, {'text': 'Hi', 'question': 'Hi'}, format='json').status_code, 403)


class SpeakableTests(SimpleTestCase):
    def test_malayalam_keeps_its_own_words(self):
        self.assertEqual(speakable('ബോസ്, **AED 1,908.05** കിട്ടാനുണ്ട്, 12% കൂടുതൽ.'),
                         'ബോസ്, 1908 ദിർഹം കിട്ടാനുണ്ട്, 12 ശതമാനം കൂടുതൽ.')

    def test_reads_like_a_person(self):
        self.assertEqual(speakable('- **Sales:** AED 704.92, up 206.6% \U0001F680\n- Order #3242'),
                         'Sales: 705 dirhams, up 206.6 percent Order number 3242')
        self.assertEqual(speakable('That is 1,908.05 dirhams.'), 'That is 1,908 dirhams.')
