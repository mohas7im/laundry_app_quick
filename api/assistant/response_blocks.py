"""Validate Claude's presentation data before returning it to the client."""
import json
from math import isfinite

from rest_framework import serializers

DIVIDER = '\n---ASSISTANT-BLOCKS---'
ACTIONS = ('overdue_orders', 'unpaid_orders', 'sales_report', 'draft_reminder')


class Text(serializers.CharField):
    def to_internal_value(self, data):
        if not isinstance(data, str):
            self.fail('invalid')
        return super().to_internal_value(data)


class Block(serializers.Serializer):
    def to_internal_value(self, data):
        if isinstance(data, dict) and data.keys() - self.fields.keys():
            raise serializers.ValidationError('Unknown field.')
        return super().to_internal_value(data)


def text(limit=400, **kwargs):
    return Text(max_length=limit, **kwargs)


def items(child, limit):
    return serializers.ListField(child=child, min_length=1, max_length=limit)


class Prose(Block):
    text = text(3000)


class Heading(Block):
    title = text(100)


class Section(Heading):
    topic = serializers.ChoiceField(choices=('production', 'collections', 'customers', 'sales', 'general'))
    subtitle = text(110, required=False)
    facts = items(text(350), 6)


class Metric(Block):
    label = text(80)
    value = text(80)
    detail = text(120, required=False)


class MetricGrid(Block):
    items = items(Metric(), 6)


class Table(Heading):
    columns = items(text(80), 8)
    rows = items(items(text(250), 8), 24)

    def validate(self, attrs):
        if any(len(row) != len(attrs['columns']) for row in attrs['rows']):
            raise serializers.ValidationError('Rows must match the column count.')
        return attrs


class Point(Block):
    label = text(80)
    value = text(40)

    def validate_value(self, value):
        try:
            number = float(value)
        except ValueError as exc:
            raise serializers.ValidationError('Expected a numeric string.') from exc
        if not isfinite(number) or abs(number) > 1e12:
            raise serializers.ValidationError('Expected a finite numeric string.')
        return value


class Chart(Heading):
    kind = serializers.ChoiceField(choices=('bar', 'line', 'donut'))
    unit = serializers.ChoiceField(choices=('AED', 'count', '%'))
    points = items(Point(), 31)

    def validate(self, attrs):
        if attrs['kind'] == 'donut':
            values = [float(point['value']) for point in attrs['points']]
            if min(values) < 0 or sum(values) <= 0:
                raise serializers.ValidationError('Donut charts need nonnegative values and a positive total.')
        return attrs


TONES = ('info', 'warning', 'success')


class Alert(Prose):
    tone = serializers.ChoiceField(choices=(*TONES, 'summary'))


class Steps(Heading):
    items = items(text(), 8)


class Status(Heading):
    tone = serializers.ChoiceField(choices=TONES)


class Progress(Heading):
    value = serializers.IntegerField(min_value=0, max_value=100)


class Actions(Block):
    items = items(serializers.ChoiceField(choices=ACTIONS), len(ACTIONS))


class FollowUps(Block):
    items = items(text(150), 4)


class Source(Block):
    period = text(100)


BLOCK_TYPES = {
    'text': Prose, 'markdown': Prose, 'heading': Heading, 'section': Section, 'kpi_grid': MetricGrid,
    'table': Table, 'chart': Chart, 'alert': Alert, 'recommendation': Prose, 'steps': Steps,
    'status': Status, 'progress': Progress, 'action_buttons': Actions, 'follow_up_questions': FollowUps,
    'data_source': Source, 'question': Prose,
}
CONTENT_TYPES = {'text', 'heading', 'markdown', 'section', 'kpi_grid', 'table', 'chart', 'alert',
                 'recommendation', 'steps', 'status', 'progress', 'question'}


def parse_response(raw: str) -> tuple[str, list[dict]]:
    fallback, separator, payload = raw.partition(DIVIDER)
    fallback = fallback.strip()
    if not fallback or fallback.startswith(('{', '[{', '```json')):
        fallback = 'I couldn’t format that response, Boss. Please try again.'
    if not separator:
        return fallback, []
    try:
        blocks = json.loads(payload)
        if not isinstance(blocks, list) or not 1 <= len(blocks) <= 16:
            return fallback, []
        validated = []
        for block in blocks:
            if not isinstance(block, dict):
                return fallback, []
            kind = block.get('type')
            schema = BLOCK_TYPES.get(kind) if isinstance(kind, str) else None
            if schema is None:
                return fallback, []
            serializer = schema(data={key: value for key, value in block.items() if key != 'type'})
            serializer.is_valid(raise_exception=True)
            validated.append({'type': kind, **serializer.validated_data})
        return fallback, validated if any(block['type'] in CONTENT_TYPES for block in validated) else []
    except (ValueError, RecursionError, serializers.ValidationError):
        return fallback, []
