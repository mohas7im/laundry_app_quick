from datetime import timedelta

from django.db import transaction
from django.db.models import F
from django.utils import timezone
from rest_framework.exceptions import NotFound, ValidationError

from common.results import ErrorCode

from .budget import DOLLAR_SCALE, VOICE_BUDGET_MESSAGE, reserve
from .chat import answer
from .config import (
    DEFAULT_REALTIME_MODEL,
    REALTIME_RATES,
    SYSTEM,
    VOICE_SECONDS,
    VOICE_TOOL_CALLS,
    AssistantUnavailable,
    env_value,
    limit,
    require_voice,
)
from .models import Usage, VoiceLease
from .onboarding import FACT_TOOLS, run_fact_tool
from .providers import key_for, post, post_json
from .tools import TOOLS, Scope, Tool, audit_tool, run_tool

REALTIME_URL = 'https://api.openai.com/v1/realtime'


def deep_analysis(question: str, user, scope: Scope) -> dict:
    outcome = 'failed'
    try:
        result = answer(user, scope, question, scope.coverage(timezone.localtime()), deep=True, voice=True)
        outcome = 'ok'
        return result
    finally:
        audit_tool('ask_claude_deep', user, scope, outcome, {'question': 'provided'})


DEEP = Tool(deep_analysis, 'Ask Claude Opus for strategy or more detailed business analysis.',
            {'question': {'type': 'string', 'maxLength': 1500}})


def start_voice(user, scope: Scope, sdp: str) -> dict:
    require_voice()
    key = key_for('OPENAI_API_KEY')
    model = env_value('REALTIME_MODEL', DEFAULT_REALTIME_MODEL)
    if model not in REALTIME_RATES:
        raise AssistantUnavailable('Voice isn’t available right now, Boss. You can still ask me here in chat.')
    reservation = limit('ASSISTANT_VOICE_RESERVE_USD', '0.50').quantize(DOLLAR_SCALE)
    if not reservation:
        raise AssistantUnavailable('Voice is disabled. You can continue in chat.')
    coverage = scope.coverage(timezone.localtime())
    tools = [{'type': 'function', 'name': name, 'description': tool.description, 'parameters': tool.schema()}
             for name, tool in {**TOOLS, **FACT_TOOLS, 'ask_claude_deep': DEEP}.items()]
    instructions = (
        f"{SYSTEM}\nAllowed branches: {', '.join(coverage['coverage']) or 'none'}. "
        'You are in voice mode. Use a warm, natural rhythm, short spoken sentences, contractions, and no emojis. '
        'Avoid reading lists aloud. Offer to put details on screen. Ask to repeat in English if needed. '
        'Clarify strategy requests before asking Claude. Give Claude the clarified scope. Its reply appears on screen. '
        'Use at most five tools per answer. Ask Boss to confirm proposed facts on screen.'
    )
    usage = reserve(user, model, reservation)
    try:
        secret = post_json(f'{REALTIME_URL}/client_secrets', {'Authorization': f'Bearer {key}'}, {
            'expires_after': {'anchor': 'created_at', 'seconds': 15},
            'session': {'type': 'realtime', 'model': model, 'instructions': instructions, 'tools': tools,
                        'output_modalities': ['audio'], 'max_output_tokens': 512,
                        'audio': {'output': {'voice': 'marin'}}},
        }, 8)
        token = secret.get('value')
        if not isinstance(token, str) or not token:
            raise AssistantUnavailable()
    except AssistantUnavailable:
        usage.delete()  # Minting a secret does not start a billable call.
        raise
    # The backend spends the ephemeral credential once. Only SDP and media reach the browser.
    reply = post(f'{REALTIME_URL}/calls', {'Authorization': f'Bearer {token}', 'Content-Type': 'application/sdp'},
                 sdp.encode('utf-8'), 10).decode('utf-8', errors='replace')
    if not reply.startswith('v=0'):
        raise AssistantUnavailable()
    lease = VoiceLease.objects.create(usage=usage, branch_id=scope.branch_id, reserved_usd=reservation,
                                      expires_at=timezone.now() + timedelta(seconds=VOICE_SECONDS))
    return {'lease': lease.pk, 'sdp': reply, 'duration_seconds': VOICE_SECONDS, **coverage}


def voice_lease(user, lease_id) -> VoiceLease:
    require_voice()
    lease = VoiceLease.objects.filter(pk=lease_id, usage__user=user, expires_at__gt=timezone.now()).first()
    if lease is None:
        raise NotFound('That voice session has ended, Boss. You can keep going in chat.')
    return lease


@transaction.atomic
def _claim_voice_tool(lease: VoiceLease) -> None:
    usage = Usage.objects.select_for_update().get(pk=lease.usage_id)
    if usage.usd > lease.reserved_usd:
        raise AssistantUnavailable(VOICE_BUDGET_MESSAGE, ErrorCode.TOO_MANY_REQUESTS)
    if not VoiceLease.objects.filter(pk=lease.pk, tool_calls__lt=VOICE_TOOL_CALLS,
                                     expires_at__gt=timezone.now()).update(tool_calls=F('tool_calls') + 1):
        raise AssistantUnavailable('This voice session has reached its tool limit.', ErrorCode.TOO_MANY_REQUESTS)


def voice_tool(user, lease: VoiceLease, name: str, arguments: dict) -> dict:
    _claim_voice_tool(lease)
    scope = Scope(lease.branch_id)
    if name in FACT_TOOLS:
        return run_fact_tool(name, arguments, user, scope)
    if name == 'ask_claude_deep':
        try:
            DEEP.validate(arguments)
        except ValidationError:
            audit_tool(name, user, scope, 'invalid')
            raise
        return deep_analysis(arguments['question'], user, scope)
    return run_tool(name, arguments, user, scope)
