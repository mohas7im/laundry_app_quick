"""Read-only owner dashboard figures and drill-down querysets."""
from calendar import monthrange
from datetime import datetime, timedelta

from django.db.models import Count, F, Max, Min, Q, QuerySet, Sum

from customers.models import Customer
from orders.models import Order
from orders.pricing import money as round_money

from .dashboard_charts import dashboard_charts
from .owner_queries import _orders, compared_periods
from .queries import ZERO, money

BALANCE = F('total') - F('paid_amount')


def sales_periods(orders: QuerySet, now: datetime) -> dict:
    periods = compared_periods(now)
    bounds = {key: current for key, (current, _) in periods.items()}
    bounds.update(last_weekday=periods['today'][1], last_week=periods['week'][1],
                  last_month=periods['month'][1])
    filters = {key: Q(created_at__gte=start, created_at__lt=end) for key, (start, end) in bounds.items()}
    totals = orders.filter(created_at__gte=min(start for start, _ in bounds.values())).aggregate(
        **{f'{key}_sales': Sum('total', filter=period) for key, period in filters.items()},
        **{f'{key}_orders': Count('id', filter=period) for key, period in filters.items()},
        **{f'{key}_customers': Count('customer_id', distinct=True, filter=period) for key, period in filters.items()},
        **{f'{key}_paid': Sum('paid_amount', filter=period) for key, period in filters.items()},
        **{f'{key}_pending': Sum(BALANCE, filter=period) for key, period in filters.items()},
    )
    return {
        key: {'sales': money(totals[f'{key}_sales']), 'orders': totals[f'{key}_orders'],
              'paid': money(totals[f'{key}_paid']), 'pending': money(totals[f'{key}_pending']),
              'from': start.isoformat(), 'until': end.isoformat(), 'customers': totals[f'{key}_customers'],
              'average_order': money(round_money((totals[f'{key}_sales'] or ZERO) / totals[f'{key}_orders']))
              if totals[f'{key}_orders'] else money(ZERO)}
        for key, (start, end) in bounds.items()
    }


def _owing(orders: QuerySet) -> QuerySet:
    return orders.filter(total__gt=F('paid_amount'))


def _customers(branch_id, now: datetime, group: str) -> QuerySet:
    customers = Customer.objects.filter(created_at__lt=now)
    if group == 'new':
        month_start = now.replace(day=1, hour=0, minute=0, second=0, microsecond=0)
        if branch_id is not None:
            customers = customers.filter(branch_id=branch_id)
        return (customers.filter(created_at__gte=month_start)
                .annotate(spend=Sum('orders__total', filter=_counted(branch_id, now)))
                .order_by('-created_at', 'id'))

    month_index = now.year * 12 + (now.month - 1) - 2
    year, zero_based_month = divmod(month_index, 12)
    month = zero_based_month + 1
    cutoff = now.replace(year=year, month=month, day=min(now.day, monthrange(year, month)[1]))
    counted = _counted(branch_id, now)
    return customers.annotate(last_order=Max('orders__created_at', filter=counted),
                              spend=Sum('orders__total', filter=counted)).filter(
        last_order__lte=cutoff,
    ).order_by('-spend', 'name', 'id')


def _counted(branch_id, now: datetime) -> Q:
    counted = Q(orders__created_at__lt=now) & ~Q(orders__status=Order.Status.CANCELLED)
    if branch_id is not None:
        counted &= Q(orders__branch_id=branch_id)
    return counted


def returning_customers(orders: QuerySet, start: datetime) -> int:
    served = orders.filter(created_at__gte=start).values('customer_id')
    return orders.filter(created_at__lt=start, customer_id__in=served).values('customer_id').distinct().count()


def customer_counts(branch_id, now: datetime) -> dict:
    return {group: _customers(branch_id, now, group).count() for group in ('lapsed', 'new')}


def _people(branch_id, orders: QuerySet, now: datetime, start: datetime) -> dict:
    new, lapsed = (_customers(branch_id, now, group) for group in ('new', 'lapsed'))
    month = orders.filter(created_at__gte=start)
    previous = Customer.objects.filter(created_at__gte=(start - timedelta(days=1)).replace(day=1),
                                       created_at__lt=start)
    if branch_id is not None:
        previous = previous.filter(branch_id=branch_id)
    top = (month.values('customer_id', name=F('customer__name'), customer_type=F('customer__customer_type'))
           .annotate(amount=Sum('total'), orders=Count('id')).order_by('-amount', 'name', 'customer_id'))
    return {
        'returning': returning_customers(orders, start), 'new_last_month': previous.count(),
        'lapsed_spend': money(lapsed.aggregate(amount=Sum('spend'))['amount']),
        'new': [customer_row(row, 'new') for row in _customer_rows(new, 'new')[:5]],
        'lapsed': [customer_row(row, 'lapsed') for row in _customer_rows(lapsed, 'lapsed')[:5]],
        'top': [customer_row(row, 'top') for row in top[:5]],
    }


def _debtors(orders: QuerySet) -> QuerySet:
    return (_owing(orders).values('customer_id', name=F('customer__name'), phone=F('customer__phone'),
                                  customer_type=F('customer__customer_type'))
            .annotate(amount=Sum(BALANCE), bills=Count('pk'), oldest=Min('created_at'))
            .order_by('-amount', 'name', 'customer_id'))


def receivable_totals(orders: QuerySet, now: datetime) -> dict:
    owing = _owing(orders)
    week, month = now - timedelta(days=8), now - timedelta(days=31)
    amounts = owing.aggregate(amount=Sum(BALANCE), customers=Count('customer_id', distinct=True),
                              bills=Count('pk'), recent=Sum(BALANCE, filter=Q(created_at__gt=week)),
                              middle=Sum(BALANCE, filter=Q(created_at__lte=week, created_at__gt=month)),
                              old=Sum(BALANCE, filter=Q(created_at__lte=month)))
    return {
        'amount': money(amounts['amount']), 'customers': amounts['customers'], 'bills': amounts['bills'],
        'aging': [money(amounts[key]) for key in ('recent', 'middle', 'old')],

    }


def shop_totals(orders: QuerySet, now: datetime) -> dict:
    ready = Q(status=Order.Status.READY)
    stale = ready & Q(ready_at__lt=now - timedelta(days=7))
    shop = orders.filter(status__in=[Order.Status.READY, Order.Status.RECEIVED]).aggregate(
        in_production=Count('pk', filter=Q(status=Order.Status.RECEIVED)),
        ready=Count('pk', filter=ready), stale=Count('pk', filter=stale),
        stale_paid=Sum('paid_amount', filter=stale),
    )
    return {**shop, 'stale_paid': money(shop['stale_paid'])}


def dashboard(branch_id, now: datetime) -> dict:
    orders = _orders(branch_id).filter(created_at__lt=now)
    start = compared_periods(now)['month'][0][0]
    owed = {
        row['customer__customer_type']: {'amount': money(row['amount']), 'bills': row['bills']}
        for row in _owing(orders).values('customer__customer_type').annotate(
            amount=Sum(BALANCE), bills=Count('id'),
        )
    }
    return {
        'as_of': now.isoformat(),
        'charts': dashboard_charts(branch_id, orders, now, start),
        'people': _people(branch_id, orders, now, start),
        'receivables': {**receivable_totals(orders, now),
                        'top': [customer_row(row, 'debtors', now) for row in _debtors(orders)[:8]]},
        'shop': shop_totals(orders, now),
        'periods': sales_periods(orders, now),
        'collections': {kind: owed.get(kind, {'amount': money(None), 'bills': 0})
                        for kind in Customer.Type.values},
        'customers': customer_counts(branch_id, now),
    }


def _customer_rows(customers: QuerySet, group: str) -> QuerySet:
    date_field = 'last_order' if group == 'lapsed' else 'created_at'
    return customers.values('id', 'name', 'phone', 'customer_type', 'spend', date=F(date_field))


def dashboard_list(branch_id, now: datetime, group: str) -> QuerySet:
    if group in (*Customer.Type.values, 'debtors'):
        orders = _orders(branch_id).filter(created_at__lt=now)
        if group in Customer.Type.values:
            orders = orders.filter(customer__customer_type=group)
        return _debtors(orders)
    return _customer_rows(_customers(branch_id, now, group), group)


def customer_row(row: dict, group: str, now: datetime | None = None) -> dict:
    data = {'id': str(row.get('customer_id', row.get('id'))), 'name': row['name'],
            'customer_type': row['customer_type']}
    if group == 'top':
        return {**data, 'amount': money(row['amount']), 'orders': row['orders']}
    data['phone'] = row['phone']
    if now is not None:
        return {**data, 'amount': money(row['amount']), 'bills': row['bills'],
                'days': (now - row['oldest']).days}
    return {**data, 'amount': money(row['spend']), 'date': row['date'].isoformat()}
