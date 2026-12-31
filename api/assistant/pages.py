from collections.abc import Callable

from django.db.models import QuerySet

PAGE_SIZE = 5
TEXT_SIZE = 600
PAGE = {'type': 'integer', 'minimum': 1, 'maximum': 100_000}


def page(rows: QuerySet, number: int, serialize: Callable, size: int = PAGE_SIZE) -> dict:
    start = (number - 1) * size
    batch = list(rows[start:start + size + 1])
    return {'items': [serialize(row) for row in batch[:size]], 'page_number': number,
            'next_page': number + 1 if len(batch) > size and number < PAGE['maximum'] else None}


def text_page(value: str, number: int) -> dict:
    start = (number - 1) * TEXT_SIZE
    end = start + TEXT_SIZE
    return {'text': value[start:end], 'page_number': number,
            'next_page': number + 1 if end < len(value) and number < PAGE['maximum'] else None}
