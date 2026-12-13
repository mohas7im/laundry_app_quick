import os
from decimal import Decimal, InvalidOperation
from pathlib import Path

from common.results import ErrorCode


class AssistantUnavailable(Exception):
    def __init__(self, message: str = 'The assistant is temporarily unavailable. Please try again shortly.',
                 code: ErrorCode = ErrorCode.NOT_CONFIGURED):
        super().__init__(message)
        self.code = code


def limit(name: str, default: str) -> Decimal:
    try:
        value = Decimal(os.getenv(name, default))
        if value.is_finite() and 0 <= value <= 100000:
            return value
    except InvalidOperation:
        pass
    raise AssistantUnavailable('The assistant budget is unavailable. Please contact your administrator.')


SYSTEM = Path(__file__).with_name('prompt.md').read_text(encoding='utf-8')
MAX_TOOL_CALLS = 5
VOICE_SECONDS = 120
VOICE_TOOL_CALLS = 15
