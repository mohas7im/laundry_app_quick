from decimal import ROUND_UP, Decimal

from django.db import transaction
from django.db.models import Case, F, Sum, When
from django.utils import timezone

from common.results import ErrorCode

from .config import REALTIME_RATES, AssistantUnavailable, limit
from .models import SpendLock, Usage, VoiceLease, VoiceUsageEvent

DOLLAR_SCALE = Decimal('0.00000001')
MILLION = Decimal(1000000)
BUDGET_MESSAGE = 'I’ve hit my spending limit, Boss. Try again later.'
VOICE_BUDGET_MESSAGE = 'This voice session reached its spending limit. You can continue in chat.'


def cost(tokens_in: int, tokens_out: int, rates: tuple[int | Decimal, int | Decimal]) -> Decimal:
    return ((tokens_in * rates[0] + tokens_out * rates[1]) / MILLION).quantize(DOLLAR_SCALE, rounding=ROUND_UP)


def _lock_budget() -> None:
    SpendLock.objects.get_or_create(pk=1)
    SpendLock.objects.select_for_update().get(pk=1)


@transaction.atomic
def reserve(user, model: str, usd: Decimal) -> Usage:
    _lock_budget()
    now = timezone.localtime()
    today = now.replace(hour=0, minute=0, second=0, microsecond=0)
    # Keep the unspent portion of each live voice reservation available to that session.
    committed = Case(
        When(voicelease__expires_at__gt=now, usd__lt=F('voicelease__reserved_usd'),
             then=F('voicelease__reserved_usd')),
        default=F('usd'),
    )
    for start, cap in ((today, limit('ASSISTANT_DAILY_USD', '5')),
                       (today.replace(day=1), limit('ASSISTANT_MONTHLY_USD', '40'))):
        spent = Usage.objects.filter(created_at__gte=start).aggregate(total=Sum(committed, default=0))['total']
        if cap <= 0 or spent + usd > cap:
            raise AssistantUnavailable(BUDGET_MESSAGE, ErrorCode.TOO_MANY_REQUESTS)
    return Usage.objects.create(user=user, model=model, usd=usd)


def settle(usage: Usage, tokens_in: int, tokens_out: int, rates: tuple[int | Decimal, int | Decimal]) -> None:
    Usage.objects.filter(pk=usage.pk).update(
        input_tokens=tokens_in, output_tokens=tokens_out, usd=cost(tokens_in, tokens_out, rates))


def _voice_cost(model: str, input_tokens: int, output_tokens: int, input_audio_tokens: int | None,
                output_audio_tokens: int | None, cached_text_tokens: int, cached_audio_tokens: int) -> Decimal:
    text_in_rate, text_out_rate, audio_in_rate, audio_out_rate, cached_text_rate, cached_audio_rate = REALTIME_RATES[model]
    # Older clients send totals only. Price those at the higher audio rates.
    audio_in = input_tokens if input_audio_tokens is None else input_audio_tokens
    audio_out = output_tokens if output_audio_tokens is None else output_audio_tokens
    total = ((input_tokens - audio_in - cached_text_tokens) * text_in_rate
             + (output_tokens - audio_out) * text_out_rate
             + (audio_in - cached_audio_tokens) * audio_in_rate + audio_out * audio_out_rate
             + cached_text_tokens * cached_text_rate + cached_audio_tokens * cached_audio_rate)
    return (total / MILLION).quantize(DOLLAR_SCALE, rounding=ROUND_UP)


@transaction.atomic
def record_voice_usage(lease: VoiceLease, response_id: str, input_tokens: int, output_tokens: int,
                       input_audio_tokens: int | None = None, output_audio_tokens: int | None = None,
                       cached_text_tokens: int = 0, cached_audio_tokens: int = 0) -> bool:
    _lock_budget()
    usage = Usage.objects.select_for_update().get(pk=lease.usage_id)
    first_report = not VoiceUsageEvent.objects.filter(lease=lease).exists()
    _, created = VoiceUsageEvent.objects.get_or_create(lease=lease, response_id=response_id)
    if created:
        estimate = _voice_cost(usage.model, input_tokens, output_tokens, input_audio_tokens, output_audio_tokens,
                               cached_text_tokens, cached_audio_tokens)
        usage.input_tokens += input_tokens
        usage.output_tokens += output_tokens
        usage.usd = estimate if first_report else usage.usd + estimate
        usage.save(update_fields=('input_tokens', 'output_tokens', 'usd'))
    return usage.usd > lease.reserved_usd
