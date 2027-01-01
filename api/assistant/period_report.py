"""One complete report for any shop dates. The database adds everything up; the model never has to."""
from __future__ import annotations

from datetime import date, datetime, timedelta
from decimal import Decimal
from typing import TYPE_CHECKING

from django.db.models import Count, F, Min, Q, Sum
from django.utils import timezone
from rest_framework.exceptions import ValidationError

from customers.models import Customer
from orders.models import Order, OrderLine, Payment
from orders.pricing import money as round_money
from reports.dashboard_queries import BALANCE
from reports.owner_queries import compared_periods, daily_sales
from reports.owner_views import MAX_RANGE_DAYS, MAX_YEAR, MIN_YEAR
from reports.queries import ZERO, day_bounds, money

if TYPE_CHECKING:
    from .tools import Metrics

LIST_SIZE = 8
DEBTORS = 15
PAST_PERIODS = ('yesterday', 'last_week', 'last_month')
METHODS = dict(Order.PaymentMethod.choices)


def month_end(day: date) -> date:
    return (day.replace(day=28) + timedelta(days=4)).replace(day=1) - timedelta(days=1)


def past_dates(period: str, today: date) -> tuple[date, date]:
    """The whole shop days of a finished period. Weeks run Sunday to Saturday."""
    if period == 'yesterday':
        return today - timedelta(days=1), today - timedelta(days=1)
    if period == 'last_week':
        sunday = today - timedelta(days=(today.weekday() + 1) % 7)
        return sunday - timedelta(days=7), sunday - timedelta(days=1)
    last = today.replace(day=1) - timedelta(days=1)
    return last.replace(day=1), last


def bounds(period: str, now: datetime) -> tuple[datetime, datetime]:
    """(start, end) of a running or a finished period."""
    if period in PAST_PERIODS:
        first, last = past_dates(period, now.date())
        return day_bounds(first)[0], day_bounds(last)[1]
    return compared_periods(now)[period][0]


def before(first: date, last: date) -> tuple[date, date]:
    """What a period is compared with: whole months with the months before, other days with as many days before."""
    if first.day == 1 and last == month_end(last):
        months = (last.year - first.year) * 12 + last.month - first.month + 1
        year, month = divmod(first.year * 12 + first.month - 1 - months, 12)
        return date(year, month + 1, 1), first - timedelta(days=1)
    return first - (last - first) - timedelta(days=1), first - timedelta(days=1)


def _figures(orders) -> dict:
    row = orders.aggregate(
        sales=Sum('total'), orders=Count('pk'), customers=Count('customer_id', distinct=True),
        paid=Sum('paid_amount'), unpaid=Sum(BALANCE, filter=Q(total__gt=F('paid_amount'))),
        unpaid_orders=Count('pk', filter=Q(total__gt=F('paid_amount'))),
        discounts=Sum('discount_amount'), vat=Sum('vat_amount'))
    count = row['orders']
    return {'sales': money(row['sales']), 'orders': count,
            'average_order': money(round_money((row['sales'] or ZERO) / count) if count else ZERO),
            'customers': row['customers'], 'paid': money(row['paid']), 'still_unpaid': money(row['unpaid']),
            'unpaid_orders': row['unpaid_orders'], 'discounts_given': money(row['discounts']),
            'vat_included': money(row['vat'])}


def _change(current: str, previous: str) -> str | None:
    old = Decimal(previous)
    return str(((Decimal(current) - old) * 100 / old).quantize(Decimal('0.1'))) if old else None


def period_report(metrics: Metrics, from_date: str, to_date: str) -> dict:
    first, last = date.fromisoformat(from_date), date.fromisoformat(to_date)
    today = metrics.now.date()
    if not all(MIN_YEAR <= day.year <= MAX_YEAR for day in (first, last)):
        raise ValidationError('Use shop dates between 2000 and 2100.')
    if not 0 <= (last - first).days < MAX_RANGE_DAYS or first > today:
        raise ValidationError('Use a past or current range of at most 366 days, first day first.')
    last = min(last, today)
    start, end = day_bounds(first)[0], day_bounds(last)[1]
    branch = metrics.scope.branch_id
    orders = metrics.orders.filter(created_at__gte=start, created_at__lt=end)
    figures = _figures(orders)

    old_first, old_last = before(first, last)
    old = _figures(metrics.orders.filter(created_at__gte=day_bounds(old_first)[0], created_at__lt=day_bounds(old_last)[1]))
    began = metrics.orders.aggregate(day=Min('created_at'))['day']
    began = timezone.localdate(began) if began else None

    taken_in = Payment.objects.filter(order__in=metrics.all_orders, created_at__gte=start, created_at__lt=end,
                                      created_at__lte=metrics.now)
    older = {row['kind']: row['amount'] for row in taken_in.filter(order__created_at__lt=start)
             .values('kind').annotate(amount=Sum('amount')).order_by('kind')}
    payments = (taken_in.values('method').annotate(taken=Sum('amount', filter=Q(kind=Payment.Kind.PAYMENT)),
                                           refunded=Sum('amount', filter=Q(kind=Payment.Kind.REFUND)))
                .order_by('method'))
    received = [(METHODS.get(row['method'], row['method']), (row['taken'] or ZERO) - (row['refunded'] or ZERO))
                for row in payments]
    services = (OrderLine.objects.filter(order__in=orders).values('service_name')
                .annotate(amount=Sum('line_total'), orders=Count('order_id', distinct=True))
                .order_by('-amount', 'service_name'))
    top = (orders.values('customer_id', 'customer__name')
           .annotate(sales=Sum('total'), count=Count('pk'), due=Sum(BALANCE, filter=Q(total__gt=F('paid_amount'))))
           .order_by('-sales', 'customer__name', 'customer_id'))
    debtors = orders.filter(total__gt=F('paid_amount')).values('customer_id', 'customer__name').annotate(
        due=Sum(BALANCE), count=Count('pk'), oldest=Min('created_at')).order_by('-due', 'customer__name', 'customer_id')
    kinds = {row['customer__customer_type']: row for row in orders.values('customer__customer_type').annotate(
        sales=Sum('total'), count=Count('pk'), due=Sum(BALANCE, filter=Q(total__gt=F('paid_amount')))).order_by()}
    new = Customer.objects.filter(created_at__gte=start, created_at__lt=end)
    if branch is not None:
        new = new.filter(branch_id=branch)
    served = orders.order_by().values('customer_id')
    daily = daily_sales(branch, first, last, before=metrics.now)
    weeks = [daily[at:at + 7] for at in range(0, len(daily), 7)]
    days_open = [day for day in daily if day['orders']]
    return {
        'from': first.isoformat(), 'to': last.isoformat(), 'currency': 'AED',
        'complete': last < today, 'first_order_in_software': began.isoformat() if began else None,
        **figures,
        'cancelled_orders': metrics.all_orders.filter(created_at__gte=start, created_at__lt=end,
                                                      status=Order.Status.CANCELLED).count(),
        'new_customers': new.count(),
        'returning_customers': metrics.orders.filter(created_at__lt=start, customer_id__in=served)
        .values('customer_id').distinct().count(),
        'money_received': {
            'basis': 'Payments taken on these dates, after refunds.',
            'for_orders_from_before_these_dates': money(older.get(Payment.Kind.PAYMENT, ZERO)
                                                        - older.get(Payment.Kind.REFUND, ZERO)),
            'total': money(sum((amount for _, amount in received), ZERO)),
            'by_method': [{'method': method, 'amount': money(amount)} for method, amount in received]},
        'services': [{'name': row['service_name'], 'sales': money(row['amount']), 'orders': row['orders']}
                     for row in services[:LIST_SIZE]],
        'customer_types': [{'type': label, 'sales': money(kinds[kind]['sales']), 'orders': kinds[kind]['count'],
                            'still_unpaid': money(kinds[kind]['due'])}
                           for kind, label in Customer.Type.choices if kind in kinds],
        'top_customers': [{'name': row['customer__name'], 'customer_id': str(row['customer_id']), 'orders': row['count'],
                           'sales': money(row['sales']), 'still_unpaid': money(row['due'])} for row in top[:LIST_SIZE]],
        'unpaid_customers': {
            'count': debtors.count(), 'shown': 'The largest balances first.',
            'largest': [{'name': row['customer__name'], 'customer_id': str(row['customer_id']), 'orders': row['count'],
                         'still_unpaid': money(row['due']), 'oldest_order': timezone.localdate(row['oldest']).isoformat()}
                        for row in debtors[:DEBTORS]]},
        'best_day': max(days_open, key=lambda day: Decimal(day['sales'])) if days_open else None,
        'weekly': [{'from': week[0]['date'], 'to': week[-1]['date'], 'orders': sum(day['orders'] for day in week),
                    'sales': money(sum((Decimal(day['sales']) for day in week), ZERO))} for week in weeks]
        if len(daily) > 7 else [],
        'daily': daily if len(daily) <= 31 else [],
        'previous': {'from': old_first.isoformat(), 'to': old_last.isoformat(), **old,
                     'sales_change_percent': _change(figures['sales'], old['sales']),
                     'usable': bool(began and began <= old_first),
                     'note': None if began and began <= old_first else
                     'The software has no complete data for the earlier dates. Do not call this growth.'},
        'not_included': 'Rent, salaries and other costs. This is sales, not profit.',
    }
