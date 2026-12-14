from collections.abc import Callable

from django.db.models import QuerySet

PAGE_SIZE = 5
TEXT_SIZE = 600
PAGE = {'type': 'integer', 'minimum': 1, 'maximum': 100_000}


def page(rows: QuerySet, number: int, serialize: Callable) -> dict:
    start = (number - 1) * PAGE_SIZE
    batch = list(rows[start:start + PAGE_SIZE + 1])
    return {'items': [serialize(row) for row in batch[:PAGE_SIZE]], 'page_number': number,
            'next_page': number + 1 if len(batch) > PAGE_SIZE and number < PAGE['maximum'] else None}


def text_page(value: str, number: int) -> dict:
    start = (number - 1) * TEXT_SIZE
    end = start + TEXT_SIZE
    return {'text': value[start:end], 'page_number': number,
            'next_page': number + 1 if end < len(value) and number < PAGE['maximum'] else None}
