"""Read-only owner dashboard figures and drill-down querysets."""
from calendar import monthrange
from datetime import datetime

from django.db.models import Count, F, Max, Q, QuerySet, Sum

from customers.models import Customer
from orders.models import Order

from .owner_queries import _orders, compared_periods
from .queries import money

BALANCE = F('total') - F('paid_amount')


def _sales(orders: QuerySet, now: datetime) -> dict:
    periods = compared_periods(now)
    bounds = {key: current for key, (current, _) in periods.items()}
    bounds['last_weekday'] = periods['today'][1]
    filters = {key: Q(created_at__gte=start, created_at__lt=end) for key, (start, end) in bounds.items()}
    totals = orders.filter(created_at__gte=min(start for start, _ in bounds.values())).aggregate(
        **{f'{key}_sales': Sum('total', filter=period) for key, period in filters.items()},
        **{f'{key}_orders': Count('id', filter=period) for key, period in filters.items()},
        **{f'{key}_paid': Sum('paid_amount', filter=period) for key, period in filters.items()},
        **{f'{key}_pending': Sum(BALANCE, filter=period) for key, period in filters.items()},
    )
    return {
        key: {'sales': money(totals[f'{key}_sales']), 'orders': totals[f'{key}_orders'],
              'paid': money(totals[f'{key}_paid']), 'pending': money(totals[f'{key}_pending']),
              'until': end.isoformat()}
        for key, (_, end) in bounds.items()
    }


def _owing(orders: QuerySet) -> QuerySet:
    return orders.filter(total__gt=F('paid_amount'))


def _customers(branch_id, now: datetime, group: str) -> QuerySet:
    customers = Customer.objects.filter(created_at__lt=now)
    if group == 'new':
        month_start = now.replace(day=1, hour=0, minute=0, second=0, microsecond=0)
        if branch_id is not None:
            customers = customers.filter(branch_id=branch_id)
        return customers.filter(created_at__gte=month_start).order_by('-created_at', 'id')

    month_index = now.year * 12 + (now.month - 1) - 2
    year, zero_based_month = divmod(month_index, 12)
    month = zero_based_month + 1
    cutoff = now.replace(year=year, month=month, day=min(now.day, monthrange(year, month)[1]))
    counted = Q(orders__created_at__lt=now) & ~Q(orders__status=Order.Status.CANCELLED)
    if branch_id is not None:
        counted &= Q(orders__branch_id=branch_id)
    return customers.annotate(last_order=Max('orders__created_at', filter=counted)).filter(
        last_order__lte=cutoff,
    ).order_by('-last_order', 'id')


def dashboard(branch_id, now: datetime) -> dict:
    orders = _orders(branch_id).filter(created_at__lt=now)
    owed = {
        row['customer__customer_type']: {'amount': money(row['amount']), 'bills': row['bills']}
        for row in _owing(orders).values('customer__customer_type').annotate(
            amount=Sum(BALANCE), bills=Count('id'),
        )
    }
    return {
        'as_of': now.isoformat(),
        'periods': _sales(orders, now),
        'collections': {kind: owed.get(kind, {'amount': money(None), 'bills': 0})
                        for kind in Customer.Type.values},
        'customers': {group: _customers(branch_id, now, group).count() for group in ('lapsed', 'new')},
    }


def dashboard_list(branch_id, now: datetime, group: str) -> QuerySet:
    if group in Customer.Type.values:
        orders = _orders(branch_id).filter(created_at__lt=now, customer__customer_type=group)
        return (_owing(orders).values('customer_id', name=F('customer__name'))
                .annotate(amount=Sum(BALANCE), bills=Count('pk')).order_by('-amount', 'name', 'customer_id'))
    date_field = 'last_order' if group == 'lapsed' else 'created_at'
    return _customers(branch_id, now, group).values('id', 'name', date=F(date_field))
