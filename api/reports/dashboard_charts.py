"""Chart series for the owner dashboard, using recorded orders and payments."""
from calendar import monthrange
from datetime import datetime, timedelta
from decimal import Decimal

from django.db.models import F, Q, Sum
from django.db.models.functions import TruncHour, TruncMonth

from orders.models import OrderLine, Payment
from orders.pricing import money as round_money

from .owner_queries import daily_sales
from .queries import ZERO, money


def _month_offset(start: datetime, offset: int) -> datetime:
    year, month = divmod(start.year * 12 + start.month - 1 + offset, 12)
    return start.replace(year=year, month=month + 1)


def _monthly(orders, start: datetime, now: datetime) -> tuple[list, str]:
    months = [_month_offset(start, offset) for offset in range(-5, 1)]
    rows = (orders.filter(created_at__gte=months[0]).annotate(month=TruncMonth('created_at'))
            .values('month').annotate(amount=Sum('total')).order_by('month'))
    amounts = {row['month']: row['amount'] for row in rows}
    elapsed = now - start
    days = monthrange(now.year, now.month)[1]
    seconds = elapsed.days * 86400 + elapsed.seconds
    projected = round_money(amounts.get(start, ZERO) * (days * 86400) / seconds) if seconds else ZERO
    return [{'date': month.date().isoformat(), 'amount': money(amounts.get(month))}
            for month in months], money(projected)


def _services(orders, start: datetime, previous_start: datetime) -> list:
    rows = (OrderLine.objects.filter(order__in=orders.filter(created_at__gte=previous_start))
            .values('service_name').annotate(
                amount=Sum('line_total', filter=Q(order__created_at__gte=start)),
                previous=Sum('line_total', filter=Q(order__created_at__lt=start)),
            ).filter(amount__isnull=False).order_by('-amount', 'service_name'))
    return [{'name': row['service_name'], 'amount': money(row['amount']), 'previous': money(row['previous'])}
            for row in rows]


def _payments(month_orders, now: datetime) -> list:
    rows = (Payment.objects.filter(order__in=month_orders, created_at__lt=now)
            .values('method').annotate(taken=Sum('amount', filter=Q(kind=Payment.Kind.PAYMENT)),
                                       refunded=Sum('amount', filter=Q(kind=Payment.Kind.REFUND)))
            .order_by('method'))
    result = [{'method': row['method'], 'amount': money((row['taken'] or ZERO) - (row['refunded'] or ZERO))}
              for row in rows]
    pending = month_orders.filter(total__gt=F('paid_amount')).aggregate(amount=Sum(F('total') - F('paid_amount')))
    return [*result, {'method': 'pending', 'amount': money(pending['amount'])}]


def sales_series(branch_id, orders, now: datetime) -> dict:
    midnight = now.replace(hour=0, minute=0, second=0, microsecond=0)
    hours = (orders.filter(created_at__gte=midnight).annotate(hour=TruncHour('created_at'))
             .values('hour').annotate(sales=Sum('total')).order_by('hour'))
    by_hour = {row['hour'].hour: row['sales'] for row in hours}
    first_hour = min(by_hour, default=now.hour)
    today = [{'date': (midnight + timedelta(hours=hour)).isoformat(), 'sales': money(by_hour.get(hour))}
             for hour in range(first_hour, now.hour + 1)]
    daily = daily_sales(branch_id, now.date() - timedelta(days=29), now.date(), before=now)
    return {'today': today, 'week': daily[-7:], 'month': daily}


def dashboard_charts(branch_id, orders, now: datetime, start: datetime) -> dict:
    series = sales_series(branch_id, orders, now)
    daily = series['month']
    monthly, projected = _monthly(orders, start, now)
    # Average completed days, so a partial day does not pull down its weekday.
    completed = daily[:-1]
    weekdays = [completed[(weekday - (now.weekday() - 29)) % 7::7] for weekday in (6, 0, 1, 2, 3, 4, 5)]
    return {
        **series,
        'monthly': monthly, 'projected': projected,
        'weekday_averages': [money(round_money(sum(Decimal(day['sales']) for day in days) / len(days)))
                             for days in weekdays],
        'best_day': max(daily, key=lambda day: Decimal(day['sales'])),
        'weekend_share': round(100 * sum(Decimal(day['sales']) for day in completed
                                        if datetime.fromisoformat(day['date']).weekday() in (4, 5))
                               / (sum(Decimal(day['sales']) for day in completed) or 1)),
        'services': _services(orders, start, _month_offset(start, -1)),
        'payments': _payments(orders.filter(created_at__gte=start), now),
    }
