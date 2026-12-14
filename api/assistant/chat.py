import json
from pathlib import Path
from time import monotonic

from rest_framework.exceptions import NotFound, ValidationError

from .budget import cost, reserve, settle
from .config import MAX_TOOL_CALLS, SYSTEM, AssistantUnavailable, env_value
from .onboarding import FACT_TOOLS, run_fact_tool
from .providers import key_for, post_json
from .response_blocks import parse_response
from .tools import TOOLS, Scope, run_tool

DEFAULT_MODEL = 'claude-sonnet-5-5'
DEFAULT_DEEP_MODEL = 'claude-opus-5-5'
# Base USD per million tokens. Verified 2026-12-13 at https://platform.claude.com/docs/en/about-claude/pricing
RATES = {
    DEFAULT_MODEL: (2, 10), DEFAULT_DEEP_MODEL: (4, 20),
    'claude-sonnet-4-6': (3, 15), 'claude-opus-4-6': (5, 25),
}
MAX_OUTPUT = 1500
STRUCTURED_OUTPUT = 2400
STRUCTURED_PROMPT = Path(__file__).with_name('structured_prompt.md').read_text(encoding='utf-8')
MAX_BODY = 45_000
ANTHROPIC_URL = 'https://api.anthropic.com/v1/messages'


def claude_call(user, key: str, payload: dict, deadline: float) -> dict:
    model = payload['model']
    timeout = min(12.0, deadline - monotonic())
    size = len(json.dumps(payload, ensure_ascii=False).encode('utf-8'))
    if timeout <= 0 or size > MAX_BODY:
        raise AssistantUnavailable('Please try a shorter question or ask for a smaller report.')
    # Prepay a conservative input estimate, including Claude's tool use framing overhead.
    rates = RATES[model]
    usage = reserve(user, model, cost(size + 1024, payload['max_tokens'], rates))
    response = post_json(ANTHROPIC_URL, {'x-api-key': key, 'anthropic-version': '2023-06-01'}, payload, timeout)
    try:
        tokens_in = response['usage']['input_tokens']
        tokens_out = response['usage']['output_tokens']
        if type(tokens_in) is not int or type(tokens_out) is not int or min(tokens_in, tokens_out) < 0:
            raise ValueError
        settle(usage, tokens_in, tokens_out, rates)
        if not isinstance(response['content'], list) or not all(isinstance(b, dict) for b in response['content']):
            raise ValueError
    except (KeyError, TypeError, ValueError) as exc:
        raise AssistantUnavailable() from exc
    return response


def answer(user, scope: Scope, question: str, coverage: dict, *, deep: bool = False,
           history: list | None = None, prefetch: tuple[str, dict] | None = None, voice: bool = False,
           structured: bool = False) -> dict:
    key = key_for('ANTHROPIC_API_KEY')
    model = (env_value('ASSISTANT_DEEP_MODEL', DEFAULT_DEEP_MODEL) if deep
             else env_value('ASSISTANT_MODEL', DEFAULT_MODEL))
    if model not in RATES:
        raise AssistantUnavailable()
    messages = [*(history or []), {'role': 'user', 'content': question}]
    facts = {name: tool for name, tool in FACT_TOOLS.items() if not voice or name == 'business_facts'}
    tools = [{'name': name, 'description': tool.description, 'input_schema': tool.schema()}
             for name, tool in {**TOOLS, **facts}.items()]
    mode = ('Write a concise answer for the screen that can also be summarized aloud. Use no emojis. '
            'Include phone numbers only if Boss explicitly asked to hear them. Leave fact proposals to Talk.' if voice else 'You are in chat. Use the chat style above.')
    system = SYSTEM + '\n' + mode + '\nCurrent allowed branch coverage and request time: ' + json.dumps(coverage)
    if structured and not voice:
        system += '\n' + STRUCTURED_PROMPT
    checked_data = False
    charts = []
    proposals = {}
    remaining = MAX_TOOL_CALLS
    deadline = monotonic() + 42
    if prefetch:
        name, arguments = prefetch
        data = run_tool(name, arguments, user, scope)
        checked_data = True
        remaining -= 1
        system += '\nVerified data for this shortcut: ' + json.dumps({name: data})
        if name == 'sales_trend':
            charts.append(data)
    for _ in range(MAX_TOOL_CALLS + 1):
        choice = {'type': 'none'} if remaining == 0 else {'type': 'auto'}
        # Verified 2026-12-13 at https://platform.claude.com/docs/en/build-with-claude/effort
        payload = {'model': model, 'max_tokens': STRUCTURED_OUTPUT if structured else MAX_OUTPUT, 'system': system, 'messages': messages.copy(),
                   'tools': tools, 'tool_choice': choice, 'output_config': {'effort': 'medium' if deep else 'low'}}
        response = claude_call(user, key, payload, deadline)
        blocks = response['content']
        calls = [block for block in blocks if block.get('type') == 'tool_use']
        if not calls and response.get('stop_reason') != 'tool_use':
            text = '\n'.join(block['text'] for block in blocks if block.get('type') == 'text'
                             and isinstance(block.get('text'), str)).strip()
            if text:
                presentation = {}
                if structured and not voice:
                    text, validated = parse_response(text)
                    presentation = {'blocks': validated if checked_data else [], 'checked_data': checked_data}
                return {'answer': text, 'charts': charts, 'fact_proposals': list(proposals.values()),
                        **coverage, **presentation}
        if len(calls) > 24 or not calls or remaining == 0:
            break
        messages.append({'role': 'assistant', 'content': blocks})
        results = []
        for call in calls:
            if not isinstance(call.get('id'), str) or not isinstance(call.get('name'), str):
                raise AssistantUnavailable()
            content = {'type': 'tool_result', 'tool_use_id': call['id']}
            if remaining > 0:
                remaining -= 1
                try:
                    name = call['name']
                    if name in facts:
                        data = run_fact_tool(name, call.get('input'), user, scope)
                        if name == 'propose_business_fact':
                            proposals[data['key']] = dict(data)
                            data.pop('confirmation')
                    else:
                        data = run_tool(name, call.get('input'), user, scope)
                        checked_data |= name != 'software_facts'
                    content['content'] = json.dumps(data, ensure_ascii=False)
                    if name == 'sales_trend':
                        charts.append(data)
                except NotFound:
                    content.update(is_error=True, content='No matching record in the allowed scope.')
                except ValidationError:
                    content.update(is_error=True, content='Invalid tool or arguments. Check the schema.')
            else:
                content.update(is_error=True, content='Tool call limit reached. Answer with the data already available.')
            results.append(content)
        messages.append({'role': 'user', 'content': results})
    raise AssistantUnavailable('I couldn’t finish that one, Boss. Try asking about one thing at a time.')
