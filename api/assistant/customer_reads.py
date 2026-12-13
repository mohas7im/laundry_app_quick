from __future__ import annotations

from datetime import timedelta
from typing import TYPE_CHECKING

from django.db.models import Count, Exists, F, Max, Min, OuterRef, Q, QuerySet, Sum
from django.utils import timezone
from rest_framework.exceptions import NotFound

from customers.models import Customer
from customers.serializers import normalize_phone
from orders.models import Order, Payment
from reports.dashboard_queries import BALANCE
from reports.owner_queries import compared_periods
from reports.queries import money

from .order_reads import order_row, payment_row
from .pages import page, text_page

if TYPE_CHECKING:
    from .tools import Metrics


def contact(row: Customer) -> dict:
    return {'id': str(row.pk), 'name': row.name, 'phone': row.phone, 'type': row.get_customer_type_display(),
            'company': row.name if row.customer_type == Customer.Type.COMPANY else None}


def customers(metrics: Metrics) -> QuerySet:
    rows = Customer.objects.filter(created_at__lt=metrics.now)
    if metrics.scope.branch_id is not None:
        orders = metrics.all_orders.filter(customer_id=OuterRef('pk'))
        rows = rows.filter(Q(branch_id=metrics.scope.branch_id) | Exists(orders))
    return rows


def customer_totals(rows: QuerySet, orders: QuerySet) -> QuerySet:
    counted = Q(orders__in=orders.order_by().values('pk'))
    owing = counted & Q(orders__total__gt=F('orders__paid_amount'))
    return rows.annotate(
        first_order=Min('orders__created_at', filter=counted), last_order=Max('orders__created_at', filter=counted),
        order_count=Count('orders', filter=counted), spend=Sum('orders__total', filter=counted),
        balance_due=Sum(F('orders__total') - F('orders__paid_amount'), filter=owing),
    )


def customer_row(row: Customer) -> dict:
    return {**contact(row), 'first_order_date': shop_date(row.first_order),
            'last_order_date': shop_date(row.last_order), 'order_count': row.order_count,
            'total_spent': money(row.spend), 'balance_due': money(row.balance_due)}


def shop_date(value) -> str | None:
    return timezone.localdate(value).isoformat() if value else None


def find_customers(metrics: Metrics, query: str, type: str | None = None, page_number: int = 1) -> dict:
    query = query.strip()
    match = Q(name__icontains=query)
    if any(char.isdigit() for char in query) and all(char in '0123456789+ ().-' for char in query):
        match |= Q(phone__contains=normalize_phone(query)) | Q(
            phone__contains=''.join(char for char in query if char.isdigit()))
    rows = customers(metrics).filter(match)
    if type:
        rows = rows.filter(customer_type=type)
    return page(customer_totals(rows, metrics.orders).order_by('name', 'pk'), page_number, customer_row)


def customer_profile(metrics: Metrics, customer_id: str, section: str | None = None, page_number: int = 1) -> dict:
    customer = customer_totals(customers(metrics).filter(pk=customer_id), metrics.orders).first()
    if customer is None:
        raise NotFound('Customer not found in this scope.')
    orders = metrics.all_orders.filter(customer_id=customer_id)
    payments = Payment.objects.filter(order__in=orders, created_at__lt=metrics.now)
    reads = {
        'orders': lambda: page(orders.select_related('customer', 'branch').order_by('-created_at', '-pk'),
                               page_number, order_row),
        'payments': lambda: page(payments.select_related('order', 'received_by').order_by('-created_at', '-pk'),
                                 page_number, payment_row),
        'notes': lambda: text_page(customer.notes, page_number),
        'address': lambda: text_page(customer.address, page_number),
    }
    detail = {'section': section, **reads[section]()} if section else {key: read() for key, read in reads.items()}
    return {'customer': {**customer_row(customer), 'email': customer.email,
                         'price_list': customer.price_list.name if customer.price_list_id else None,
                         'discount_percent': str(customer.discount_percent)}, **detail}


def top_customers(metrics: Metrics, period: str, by: str = 'spend', page_number: int = 1) -> dict:
    start, end = compared_periods(metrics.now)[period][0]
    orders = metrics.orders.filter(created_at__gte=start, created_at__lt=end)
    field = {'spend': 'spend', 'orders': 'order_count', 'balance': 'balance_due'}[by]
    rows = customer_totals(customers(metrics), orders).filter(order_count__gt=0)
    if by == 'balance':
        rows = rows.filter(balance_due__gt=0)
    return {'period': period, 'by': by, **page(rows.order_by(F(field).desc(nulls_last=True), 'name', 'pk'),
                                             page_number, customer_row)}


def lapsed_customers(metrics: Metrics, days: int, page_number: int = 1) -> dict:
    rows = customer_totals(customers(metrics), metrics.orders).filter(last_order__lte=metrics.now - timedelta(days=days))
    return {'days': days, **page(rows.order_by('last_order', 'name', 'pk'), page_number, customer_row)}


def money_due_by_customer(metrics: Metrics, aging: bool, page_number: int = 1) -> dict:
    amounts = {'balance_due': Sum(BALANCE), 'oldest': Min('created_at'), 'bills': Count('pk')}
    if aging:
        recent, middle = metrics.now - timedelta(days=8), metrics.now - timedelta(days=31)
        amounts.update(recent=Sum(BALANCE, filter=Q(created_at__gt=recent)),
                       middle=Sum(BALANCE, filter=Q(created_at__lte=recent, created_at__gt=middle)),
                       older=Sum(BALANCE, filter=Q(created_at__lte=middle)))
    rows = (metrics.orders.filter(total__gt=F('paid_amount'))
            .values('customer_id', 'customer__name', 'customer__phone', 'customer__customer_type')
            .annotate(**amounts).order_by('oldest', 'customer__name', 'customer_id'))

    def debtor(row: dict) -> dict:
        customer = Customer(pk=row['customer_id'], name=row['customer__name'], phone=row['customer__phone'],
                            customer_type=row['customer__customer_type'])
        result = {**contact(customer), 'balance_due': money(row['balance_due']), 'bills': row['bills'],
                  'oldest_order_date': shop_date(row['oldest']), 'oldest_age_days': (metrics.now - row['oldest']).days}
        if aging:
            result['aging'] = {label: money(row[key]) for label, key in
                               zip(('0-7 days', '8-30 days', 'Over 30 days'), ('recent', 'middle', 'older'), strict=True)}
        return result

    return page(rows, page_number, debtor)
