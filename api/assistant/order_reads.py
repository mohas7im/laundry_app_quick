from __future__ import annotations

from datetime import date, datetime
from typing import TYPE_CHECKING
from uuid import UUID

from django.db.models import Q
from rest_framework.exceptions import NotFound, ValidationError

from orders.models import Order, OrderLine, OrderLineUpcharge, OrderStatusHistory, Payment
from reports.owner_views import MAX_RANGE_DAYS, MAX_YEAR, MIN_YEAR
from reports.queries import day_bounds, money

from .pages import page, text_page

if TYPE_CHECKING:
    from .tools import Metrics


def order_row(order: Order) -> dict:
    return {'id': str(order.pk), 'number': order.number, 'branch': order.branch.name,
            'customer': order.customer.name, 'customer_id': str(order.customer_id), 'status': order.status,
            'created_at': order.created_at.isoformat(), 'ready_by': order.ready_by.isoformat(),
            'total': money(order.total), 'paid': money(order.paid_amount),
            'balance_due': money(max(order.balance, 0) if order.status != Order.Status.CANCELLED else None)}


def payment_row(payment: Payment) -> dict:
    return {'order_id': str(payment.order_id), 'number': payment.order.number,
            'kind': payment.kind, 'method': payment.method, 'amount': money(payment.amount),
            'received_by': payment.received_by.full_name, 'at': payment.created_at.isoformat(), 'reason': payment.reason}


def overdue_filter(now: datetime) -> Q:
    return Q(status=Order.Status.RECEIVED, ready_by__lt=now)


def find_orders(metrics: Metrics, filters: dict | None = None, page_number: int = 1) -> dict:
    filters = filters or {}
    orders = metrics.all_orders.select_related('customer', 'branch')
    for key, field in (('status', 'status'), ('customer', 'customer_id')):
        if key in filters:
            orders = orders.filter(**{field: filters[key]})
    if 'branch' in filters:
        branch = filters['branch'].strip()
        try:
            branch_id = UUID(branch)
        except ValueError:
            orders = orders.filter(Q(branch__name__iexact=branch) | Q(branch__code__iexact=branch))
        else:
            orders = orders.filter(branch_id=branch_id)
    first = date.fromisoformat(filters['from_date']) if 'from_date' in filters else None
    last = date.fromisoformat(filters['to_date']) if 'to_date' in filters else None
    if any(not MIN_YEAR <= day.year <= MAX_YEAR for day in (first, last) if day):
        raise ValidationError('Use shop dates between 2000 and 2100.')
    if first and last and not 0 <= (last - first).days < MAX_RANGE_DAYS:
        raise ValidationError('Use an ascending date range of at most 366 days.')
    if first:
        orders = orders.filter(created_at__gte=day_bounds(first)[0])
    if last:
        orders = orders.filter(created_at__lt=day_bounds(last)[1])
    if 'overdue' in filters:
        overdue = overdue_filter(metrics.now)
        orders = orders.filter(overdue if filters['overdue'] else ~overdue)
    return page(orders.order_by('-created_at', '-pk'), page_number, order_row)


def line_row(line: OrderLine) -> dict:
    return {'id': str(line.pk), 'item': line.item_name, 'service': line.service_name, 'quantity': str(line.quantity),
            'pricing_type': line.pricing_type, 'unit_price': money(line.unit_price),
            'min_price': str(line.min_price) if line.min_price is not None else None,
            'total': money(line.line_total), 'upcharges': money(line.upcharge_total),
            'list_price': str(line.list_price) if line.list_price is not None else None,
            'price_reason': line.price_reason, 'notes': line.notes}


def history_row(event: OrderStatusHistory) -> dict:
    return {'status': event.status, 'stage': event.stage_name, 'note': event.note,
            'changed_by': event.changed_by.full_name, 'at': event.changed_at.isoformat()}


def upcharge_row(charge: OrderLineUpcharge) -> dict:
    return {'line_id': str(charge.line_id), 'name': charge.name, 'type': charge.charge_type,
            'rate': money(charge.rate), 'amount': money(charge.amount)}


def order_detail(metrics: Metrics, order_id: str, section: str | None = None, page_number: int = 1) -> dict:
    order = metrics.all_orders.select_related('customer', 'branch', 'created_by', 'price_list',
                                              'discount_approved_by', 'stage').filter(pk=order_id).first()
    if order is None:
        raise NotFound('Order not found in this scope.')
    sections = {
        'items': (order.lines.order_by('position', 'pk'), line_row),
        'history': (order.history.filter(changed_at__lt=metrics.now).select_related('changed_by')
                    .order_by('-changed_at', '-pk'), history_row),
        'payments': (order.payments.filter(created_at__lt=metrics.now).select_related('received_by')
                     .order_by('-created_at', '-pk'), payment_row),
        'upcharges': (OrderLineUpcharge.objects.filter(line__order=order).order_by('line__position', 'pk'), upcharge_row),
    }
    if section == 'notes':
        detail = {'section': section, **text_page(order.notes, page_number)}
    elif section:
        rows, serialize = sections[section]
        detail = {'section': section, **page(rows, page_number, serialize)}
    else:
        detail = {key: page(rows, page_number, serialize) for key, (rows, serialize) in sections.items()}
        detail['notes'] = text_page(order.notes, page_number)
    return {'order': {**order_row(order), 'taken_by': order.created_by.full_name,
                      'price_list': order.price_list.name, 'subtotal': money(order.subtotal),
                      'discount_amount': money(order.discount_amount), 'discount_reason': order.discount_reason,
                      'discount_approved_by': order.discount_approved_by.full_name if order.discount_approved_by else None,
                      'vat': money(order.vat_amount), 'payment_method': order.payment_method,
                      'stage': order.stage.name if order.stage else None,
                      'rack': order.rack, 'express': order.is_express, 'preferences': order.preferences,
                      'ready_at': order.ready_at.isoformat() if order.ready_at else None,
                      'collected_at': order.collected_at.isoformat() if order.collected_at else None},
            **detail}
