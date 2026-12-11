"""
The numbers behind the owner's reports (/api/owner/...). Read-only: nothing here writes.
For every branch, or for one when `branch_id` is given. Days, weeks (Sunday to Saturday)
and months are shop time (Asia/Dubai).

    sales  = totals of the orders taken in the period (not cancelled), VAT included
    owed   = total - paid, on orders that are not cancelled
    age    = whole days since the order was taken

Totals are summed in the database; Python only shapes the result.
"""
from datetime import date, datetime, timedelta

from django.db.models import Count, F, Max, Min, Q, Sum
from django.db.models.functions import TruncDate
from django.utils import timezone

from customers.models import Customer
from orders.models import Order
from orders.pricing import money as round_money

from .queries import ZERO, day_bounds, money

LAPSED_DAYS = 60       # no order for this long: the customer has stopped coming
STALE_READY_DAYS = 7   # ready on the rack for longer than this: chase the customer
LIST_LIMIT = 50        # longest "recent / lapsed" list; the counts are always complete
TOP_LIMIT = 10


def _orders(branch_id):
    orders = Order.objects.exclude(status=Order.Status.CANCELLED)
    return orders.filter(branch_id=branch_id) if branch_id else orders


def _taken(branch_id, first: date, last: date):
    """Orders taken on the shop days first..last (both included)."""
    return _orders(branch_id).filter(created_at__gte=day_bounds(first)[0], created_at__lt=day_bounds(last)[1])


def _who(row) -> dict:
    return {'id': str(row['customer_id']), 'name': row['customer__name'],
            'customer_type': row['customer__customer_type']}


def totals(branch_id, first: date, last: date) -> dict:
    agg = _taken(branch_id, first, last).aggregate(
        sales=Sum('total'), orders=Count('id'), customers=Count('customer_id', distinct=True))
    sales, count = agg['sales'] or ZERO, agg['orders']
    return {
        'from': first.isoformat(),
        'to': last.isoformat(),
        'sales': money(sales),
        'orders': count,
        'average_order': str(round_money(sales / count if count else ZERO)),
        'customers': agg['customers'],
    }


def compared_periods(today: date) -> dict:
    """
    {name: (this period, the period it is compared with)}, each as (first day, last day):
    today so far / the same weekday last week (the whole day); this week so far / the same
    days of last week; this month so far / the same days of last month (a shorter month
    stops at its last day).
    """
    week = timedelta(days=7)
    week_start = today - timedelta(days=(today.weekday() + 1) % 7)  # Sunday
    month_start = today.replace(day=1)
    last_month_end = month_start - timedelta(days=1)
    last_month_start = last_month_end.replace(day=1)
    return {
        'today': ((today, today), (today - week, today - week)),
        'week': ((week_start, today), (week_start - week, today - week)),
        'month': ((month_start, today),
                  (last_month_start, min(last_month_start + timedelta(days=today.day - 1), last_month_end))),
    }


def summary(branch_id, today: date) -> dict:
    return {name: {**totals(branch_id, *current), 'previous': totals(branch_id, *previous)}
            for name, (current, previous) in compared_periods(today).items()}


def daily_sales(branch_id, first: date, last: date) -> list:
    """Sales and orders of each shop day first..last, days without orders included."""
    rows = (_taken(branch_id, first, last).annotate(day=TruncDate('created_at')).values('day')
            .annotate(sales=Sum('total'), orders=Count('id')).order_by('day'))
    by_day = {row['day']: row for row in rows}
    days = [first + timedelta(days=n) for n in range((last - first).days + 1)]
    return [{'date': day.isoformat(), 'sales': money(by_day[day]['sales'] if day in by_day else ZERO),
             'orders': by_day[day]['orders'] if day in by_day else 0} for day in days]


def receivables(branch_id, now: datetime) -> dict:
    """
    Money owed: in all, company / individual, by the bill's age, on orders already taken
    away, and per customer (the biggest debt first).

    One query, one row per customer who owes; every total is added up from those rows.
    So the totals and the customer list are the same moment and always agree, even when
    a payment is taken while the report is being read.
    """
    owed = F('total') - F('paid_amount')
    week_old, month_old = now - timedelta(days=8), now - timedelta(days=31)
    ages = {  # label: (name in the query, which bills)
        '0-7': ('week', Q(created_at__gt=week_old)),
        '8-30': ('month', Q(created_at__lte=week_old, created_at__gt=month_old)),
        'over_30': ('older', Q(created_at__lte=month_old)),
    }
    sums = {'all': None, 'collected': Q(status=Order.Status.COLLECTED), **dict(ages.values())}
    rows = list(
        _orders(branch_id).filter(total__gt=F('paid_amount'))
        .values('customer_id', 'customer__name', 'customer__customer_type')
        .annotate(oldest=Min('created_at'),
                  **{f'owed_{key}': Sum(owed, filter=cond) for key, cond in sums.items()},
                  **{f'bills_{key}': Count('id', filter=cond) for key, cond in sums.items()})
        .order_by('-owed_all', 'customer__name', 'customer_id'))
    companies = [row for row in rows if row['customer__customer_type'] == Customer.Type.COMPANY]
    individuals = [row for row in rows if row['customer__customer_type'] != Customer.Type.COMPANY]

    def part(key, of=rows):
        return {'amount': money(sum((row[f'owed_{key}'] or ZERO for row in of), ZERO)),
                'bills': sum(row[f'bills_{key}'] for row in of)}

    return {
        **part('all'),
        'customers': len(rows),
        'company': part('all', companies),
        'individual': part('all', individuals),
        'collected_unpaid': part('collected'),  # taken away without paying in full
        'aging': [{'days': label, **part(key)} for label, (key, _) in ages.items()],
        'by_customer': [{**_who(row), 'amount': money(row['owed_all']), 'bills': row['bills_all'],
                         'collected_unpaid_bills': row['bills_collected'],
                         'oldest_bill_days': (now - row['oldest']).days} for row in rows],
    }


def customers(branch_id, today: date, now: datetime) -> dict:
    """New this month, lapsed (ordered before, nothing for LAPSED_DAYS) and this month's top customers."""
    month_start = today.replace(day=1)
    new = Customer.objects.filter(created_at__gte=day_bounds(month_start)[0])
    if branch_id:
        new = new.filter(branch_id=branch_id)  # where the customer was registered

    counted = ~Q(orders__status=Order.Status.CANCELLED)
    if branch_id:
        counted &= Q(orders__branch_id=branch_id)
    lapsed = (Customer.objects.annotate(last_order=Max('orders__created_at', filter=counted),
                                        spend=Sum('orders__total', filter=counted))
              .filter(last_order__lt=now - timedelta(days=LAPSED_DAYS)).order_by('-spend', 'name', 'id'))

    top = (_taken(branch_id, month_start, today).values('customer_id', 'customer__name', 'customer__customer_type')
           .annotate(sales=Sum('total'), orders=Count('id')).order_by('-sales', 'customer__name', 'customer_id'))

    def person(c):
        return {'id': str(c.id), 'name': c.name, 'customer_type': c.customer_type}

    return {
        'new_this_month': {
            'count': new.count(),
            'recent': [{**person(c), 'created_at': timezone.localtime(c.created_at).isoformat()}
                       for c in new.order_by('-created_at', 'id')[:LIST_LIMIT]],
        },
        'lapsed': {
            'days': LAPSED_DAYS,
            'count': lapsed.count(),
            'customers': [{**person(c), 'lifetime_spend': money(c.spend),
                           'last_order_at': timezone.localtime(c.last_order).isoformat()}
                          for c in lapsed[:LIST_LIMIT]],
        },
        'top_this_month': [{**_who(row), 'sales': money(row['sales']), 'orders': row['orders']}
                           for row in top[:TOP_LIMIT]],
    }


def shop_now(branch_id, now: datetime) -> dict:
    """Orders in the shop: being worked on, ready to collect, and ready for too long."""
    ready = Q(status=Order.Status.READY)
    return _orders(branch_id).filter(status__in=[Order.Status.RECEIVED, Order.Status.READY]).aggregate(
        in_production=Count('id', filter=Q(status=Order.Status.RECEIVED)),
        ready=Count('id', filter=ready),
        ready_over_7_days=Count('id', filter=ready & Q(ready_at__lt=now - timedelta(days=STALE_READY_DAYS))),
    )
