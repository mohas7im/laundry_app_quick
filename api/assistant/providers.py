import json
import os
from urllib.error import URLError
from urllib.request import HTTPRedirectHandler, Request, build_opener

from .config import AssistantUnavailable


class NoRedirect(HTTPRedirectHandler):
    def redirect_request(self, *args, **kwargs):
        return None


OPENER = build_opener(NoRedirect)
MAX_RESPONSE_BYTES = 256_000


def key_for(name: str) -> str:
    key = os.getenv(name, '')
    if not key:
        raise AssistantUnavailable('This assistant feature is unavailable until it is configured.')
    return key


def post(url: str, headers: dict, body: bytes, timeout: float) -> bytes:
    request = Request(url, method='POST', headers=headers, data=body)
    try:
        with OPENER.open(request, timeout=timeout) as response:
            content = response.read(MAX_RESPONSE_BYTES + 1)
        if len(content) <= MAX_RESPONSE_BYTES:
            return content
    except (URLError, OSError, ValueError):
        pass
    raise AssistantUnavailable()


def post_json(url: str, headers: dict, body: dict, timeout: float) -> dict:
    content = post(url, {**headers, 'Content-Type': 'application/json'},
                   json.dumps(body, ensure_ascii=False).encode('utf-8'), timeout)
    try:
        result = json.loads(content)
        if isinstance(result, dict):
            return result
    except (UnicodeError, ValueError):
        pass
    raise AssistantUnavailable()
