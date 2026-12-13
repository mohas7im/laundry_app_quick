from decimal import ROUND_UP, Decimal

from django.db import transaction
from django.db.models import F, Sum
from django.utils import timezone

from common.results import ErrorCode

from .config import AssistantUnavailable, limit
from .models import SpendLock, Usage, VoiceLease, VoiceUsageEvent

DOLLAR_SCALE = Decimal('0.00000001')
MILLION = Decimal(1000000)
BUDGET_MESSAGE = 'The assistant has reached its spending limit. Please try again after the budget resets.'


def cost(tokens_in: int, tokens_out: int, rates: tuple[int, int]) -> Decimal:
    return ((tokens_in * rates[0] + tokens_out * rates[1]) / MILLION).quantize(DOLLAR_SCALE, rounding=ROUND_UP)


@transaction.atomic
def reserve(user, model: str, usd: Decimal) -> Usage:
    SpendLock.objects.get_or_create(pk=1)
    SpendLock.objects.select_for_update().get(pk=1)
    today = timezone.localtime().replace(hour=0, minute=0, second=0, microsecond=0)
    for start, cap in ((today, limit('ASSISTANT_DAILY_USD', '3')),
                       (today.replace(day=1), limit('ASSISTANT_MONTHLY_USD', '25'))):
        spent = Usage.objects.filter(created_at__gte=start).aggregate(total=Sum('usd'))['total'] or Decimal(0)
        if cap <= 0 or spent + usd > cap:
            raise AssistantUnavailable(BUDGET_MESSAGE, ErrorCode.TOO_MANY_REQUESTS)
    return Usage.objects.create(user=user, model=model, usd=usd)


def settle(usage: Usage, tokens_in: int, tokens_out: int, rates: tuple[int, int]) -> None:
    Usage.objects.filter(pk=usage.pk).update(
        input_tokens=tokens_in, output_tokens=tokens_out, usd=cost(tokens_in, tokens_out, rates))


@transaction.atomic
def record_voice_usage(lease: VoiceLease, response_id: str, tokens_in: int, tokens_out: int) -> None:
    _, created = VoiceUsageEvent.objects.get_or_create(lease=lease, response_id=response_id)
    if created:
        Usage.objects.filter(pk=lease.pk).update(
            input_tokens=F('input_tokens') + tokens_in, output_tokens=F('output_tokens') + tokens_out)
