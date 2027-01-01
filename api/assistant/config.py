import os
from decimal import Decimal, InvalidOperation
from pathlib import Path

from common.results import ErrorCode


class AssistantUnavailable(Exception):
    def __init__(self, message: str = 'I can’t answer right now, Boss. Give it another try in a moment.',
                 code: ErrorCode = ErrorCode.NOT_CONFIGURED):
        super().__init__(message)
        self.code = code


def env_value(name: str, default: str) -> str:
    return os.getenv(name, '').strip() or default


def require_voice() -> None:
    if env_value('ASSISTANT_VOICE_ENABLED', 'false').lower() != 'true':
        raise AssistantUnavailable('Voice is taking a break, Boss. You can still ask me here in chat.')


def limit(name: str, default: str) -> Decimal:
    try:
        value = Decimal(env_value(name, default))
        if value.is_finite() and 0 <= value <= 100000:
            return value
    except InvalidOperation:
        pass
    raise AssistantUnavailable()


SYSTEM = Path(__file__).with_name('prompt.md').read_text(encoding='utf-8')
# What the app can and cannot do today. Update it with every release.
SOFTWARE = Path(__file__).with_name('software-facts.md').read_text(encoding='utf-8')
MAX_TOOL_CALLS = 8
# One model call may take 30 s and a whole answer 55 s. The web server gives a request 75 s (gunicorn --timeout).
CALL_SECONDS = 30.0
ANSWER_SECONDS = 55
VOICE_SECONDS = 120
VOICE_TOOL_CALLS = 15


# USD per million tokens, verified 2026-12-13.
# https://developers.openai.com/api/docs/models/gpt-realtime
# https://developers.openai.com/api/docs/pricing
# Each entry is (text input, text output, audio input, audio output, cached text input, cached audio input).
DEFAULT_REALTIME_MODEL = 'gpt-realtime'
_REALTIME_RATES = (4, 16, 32, 64, Decimal('0.40'), Decimal('0.40'))
REALTIME_RATES = {
    DEFAULT_REALTIME_MODEL: _REALTIME_RATES,
    'gpt-realtime-2025-08-28': _REALTIME_RATES,
    'gpt-realtime-2.1': (4, 24, 32, 64, Decimal('0.40'), Decimal('0.40')),
    'gpt-realtime-2.1-mini': (Decimal('0.60'), Decimal('2.40'), 10, 20, Decimal('0.06'), Decimal('0.30')),
}
