from __future__ import annotations

from typing import TYPE_CHECKING

from django.db.models import Count, Exists, F, OuterRef, Q, QuerySet, Sum

from accounts.models import User
from cashier.models import Shift
from orders.models import Order, OrderStatusHistory, Payment
from reports.owner_queries import compared_periods
from reports.queries import money

from .pages import page

if TYPE_CHECKING:
    from .tools import Metrics


def staff_performance(metrics: Metrics, period: str, page_number: int = 1) -> dict:
    start, end = compared_periods(metrics.now)[period][0]
    intake = metrics.all_orders.filter(created_at__gte=start)
    history = OrderStatusHistory.objects.filter(order__in=metrics.all_orders, changed_at__gte=start, changed_at__lt=end)
    cash = Payment.objects.filter(order__in=metrics.all_orders, method=Order.PaymentMethod.CASH,
                                  created_at__gte=start, created_at__lt=end)
    shifts = Shift.objects.filter(closed_at__gte=start, closed_at__lt=end,
                                  expected_cash__isnull=False, counted_cash__isnull=False)
    if metrics.scope.branch_id is not None:
        shifts = shifts.filter(branch_id=metrics.scope.branch_id)
    staff = User.objects.filter(
        Exists(intake.filter(created_by=OuterRef('pk'))) | Exists(history.filter(changed_by=OuterRef('pk'))) |
        Exists(cash.filter(received_by=OuterRef('pk'))) | Exists(shifts.filter(opened_by=OuterRef('pk')))
    ).order_by('full_name', 'pk')
    result = page(staff, page_number, lambda user: {'staff_id': str(user.pk), 'name': user.full_name})
    ids = [row['staff_id'] for row in result['items']]
    figures = staff_figures(intake, history, cash, shifts, ids)
    for row in result['items']:
        row.update(figures[row['staff_id']])
    return {'period': period, 'from': start.isoformat(), 'until': end.isoformat(),
            'discount_basis': 'Current discounts on orders taken by each staff member in this period.',
            'driver_activity': 'Pickup and delivery attribution is not recorded in this release.', **result}


def staff_figures(intake: QuerySet, history: QuerySet, cash: QuerySet, shifts: QuerySet,
                  ids: list[str]) -> dict:
    timeline = Q(note__startswith='Edited: Custom item: ') | Q(note__startswith='Edited: Price changed: ')
    edits = Q(note__startswith='Edited:') & ~timeline
    status_changes = ~Q(note__startswith='Edited:') & ~Q(
        note__startswith='Custom item: ') & ~Q(note__startswith='Price changed: ')
    groups = (
        ('created_by_id', intake, {
            'orders_taken': Count('pk'), 'discounted_orders_taken': Count('pk', filter=Q(discount_amount__gt=0)),
            'discounts_on_orders_taken': Sum('discount_amount'),
        }),
        ('changed_by_id', history, {
            'marked_ready': Count('pk', filter=status_changes & Q(status=Order.Status.READY)),
            'marked_collected': Count('pk', filter=status_changes & Q(status=Order.Status.COLLECTED)),
            'order_edits': Count('pk', filter=edits),
        }),
        ('received_by_id', cash, {'cash_received': Sum('amount', filter=Q(kind=Payment.Kind.PAYMENT)),
                                  'cash_refunded': Sum('amount', filter=Q(kind=Payment.Kind.REFUND))}),
        ('opened_by_id', shifts, {'closed_shifts_counted': Count('pk'),
                                  'cash_up_difference': Sum(F('counted_cash') - F('expected_cash'))}),
    )
    figures = {key: {} for key in ids}
    for field, rows, fields in groups:
        grouped = rows.filter(**{f'{field}__in': ids}).order_by().values(field).annotate(**fields)
        by_id = {str(row[field]): row for row in grouped}
        for key in ids:
            for metric, expression in fields.items():
                value = by_id.get(key, {}).get(metric)
                figures[key][metric] = (None if metric == 'cash_up_difference' and value is None else
                                        money(value) if isinstance(expression, Sum) else value or 0)
    return figures
