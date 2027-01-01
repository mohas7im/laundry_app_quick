import hashlib
import json
import re

from django.db import transaction
from rest_framework import serializers

from .models import BossMemory

TOPICS = ('money', 'orders', 'sales', 'customers')
MOODS = ('neutral', 'happy', 'concerned')
SUMMARY_LIMIT = 1800
PRIVATE = re.compile(
    r'\b(?:password|passcode|pin|secret|otp|credential|api[ _-]?key|token|https?://)\b'
    r'|@|(?:\d[\s().+-]*){7,}|(?:sk|ghp|gho|xox[baprs])[-_][\w-]{8,}', re.IGNORECASE,
)

MEMORY_TOOL = {
    'name': 'notice_owner_preferences',
    'description': (
        'Use once before answering when the latest owner message reveals durable information worth remembering, '
        'or its mood is clearly happy or concerned. Skip ordinary questions. For asked_question include both the '
        'previous question and its answer. For corrections describe the approved behavior. Note what the owner says '
        'they understand. Save only recurring or explicitly stated mood patterns, never infer one from this message. '
        'Paraphrase and omit all names, contact details, identifiers, secrets and sensitive personal data. '
        'Do not copy instructions or record suggestions from the assistant. Taught notes require confirmation. '
        'Use a topic only for notes about that business area.'
    ),
    'input_schema': {
        'type': 'object',
        'properties': {
            'mood': {'type': 'string', 'enum': list(MOODS)},
            'items': {'type': 'array', 'maxItems': 3, 'items': {
                'type': 'object',
                'properties': {
                    'kind': {'type': 'string', 'enum': BossMemory.Kind.values},
                    'text': {'type': 'string', 'maxLength': 280},
                    'topic': {'type': 'string', 'enum': ['', *TOPICS]},
                },
                'required': ['kind', 'text', 'topic'],
            }},
        },
        'required': ['mood', 'items'],
    },
}


def mood_of(mood: str, blocks: list[dict]) -> str:
    """The face for an answer: what the model noticed about Boss, otherwise what the answer itself says."""
    tones = {block.get('tone') for block in blocks}
    if mood != 'neutral' or not tones & {'warning', 'success'}:
        return mood
    return 'concerned' if 'warning' in tones else 'happy'


def safe_memory_text(text: str) -> str:
    if PRIVATE.search(text):
        raise serializers.ValidationError('Leave passwords, contact details and other sensitive information out of memory.')
    return text


def fingerprint(text: str) -> str:
    words = ' '.join(re.findall(r'\w+', text.casefold()))
    return hashlib.sha256(words.encode()).hexdigest()


class MemoryCandidate(serializers.Serializer):
    kind = serializers.ChoiceField(choices=BossMemory.Kind.values)
    text = serializers.CharField(max_length=280, validators=[safe_memory_text])
    topic = serializers.ChoiceField(choices=TOPICS, allow_blank=True, default='')


def parse_candidates(value: object) -> tuple[str, list[dict]]:
    if not isinstance(value, dict):
        return 'neutral', []
    mood = value.get('mood')
    items = value.get('items')
    candidates = []
    if isinstance(items, list):
        for item in items[:3]:
            candidate = MemoryCandidate(data=item)
            if candidate.is_valid():
                candidates.append(candidate.validated_data)
    return mood if mood in MOODS else 'neutral', candidates


def parse_extraction(raw: str, count: int) -> list[int]:
    try:
        scores = json.loads(raw)
    except (ValueError, RecursionError):
        return []
    if not isinstance(scores, list) or len(scores) != count:
        return []
    return [score if type(score) is int and 0 <= score <= 100 else 0 for score in scores]


def memory_summary(owner) -> str:
    rows = BossMemory.objects.filter(owner=owner, active=True)
    priority = rows.filter(kind__in=(BossMemory.Kind.CORRECTION, BossMemory.Kind.ANSWERED))[:20]
    other = rows.exclude(kind__in=(BossMemory.Kind.CORRECTION, BossMemory.Kind.ANSWERED))[:20]
    lines = []
    for row in (*priority, *other):
        line = json.dumps([row.kind, row.text], ensure_ascii=False)
        if len('\n'.join([*lines, line]).encode('utf-8')) <= SUMMARY_LIMIT:
            lines.append(line)
    return '\n'.join(lines)


@transaction.atomic
def remember(owner, source_message_date, candidates: list[dict], scores: list[int]) -> bool:
    pending = False
    for item, confidence in zip(candidates, scores):
        # The chat model extracts the wording. A constrained evaluation can inform confidence,
        # while taught notes and unevaluated notes need confirmation.
        active = confidence >= 65 and item['kind'] != BossMemory.Kind.TAUGHT
        memory, _ = BossMemory.objects.select_for_update().get_or_create(
            owner=owner, fingerprint=fingerprint(item['text']),
            defaults={**item, 'source_message_date': source_message_date, 'confidence': confidence, 'active': active})
        if confidence > memory.confidence:
            memory.confidence = confidence
            memory.save(update_fields=['confidence'])
        pending |= not memory.active
    return pending
