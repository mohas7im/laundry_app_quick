from collections.abc import Callable
from dataclasses import dataclass
from datetime import datetime
from pathlib import Path
from uuid import UUID

from django.db.models import Avg, Count, Exists, F, OuterRef, Q
from django.utils import timezone
from rest_framework import serializers

from branches.models import Branch
from orders.models import Order, OrderStatusHistory
from reports import dashboard_queries as boss
from reports.dashboard_charts import sales_series
from reports.owner_queries import _orders, compared_periods
from reports.owner_views import snapshot

from .models import ToolAudit

PERIODS = ('today', 'week', 'month')
COMPARISONS = {'today': 'last_weekday', 'week': 'last_week', 'month': 'last_month'}


@dataclass(frozen=True)
class Scope:
    branch_id: UUID | None

    def coverage(self, now: datetime) -> dict:
        branches = Branch.objects.all()  # IsOwner has organization-wide access, as in the Boss reports.
        if self.branch_id is not None:
            branches = branches.filter(pk=self.branch_id)
        branches = branches.filter(Exists(Order.objects.filter(branch_id=OuterRef('pk'), created_at__lt=now)))
        return {'coverage': list(branches.values_list('name', flat=True)), 'as_of': now.isoformat(),
                'coverage_note': 'Data from this software only.'}

    @property
    def audit_scope(self) -> str:
        return str(self.branch_id) if self.branch_id else 'all'


@dataclass(frozen=True)
class Metrics:
    scope: Scope
    now: datetime

    @property
    def orders(self):
        return _orders(self.scope.branch_id).filter(created_at__lt=self.now)

    def sales_summary(self, period: str) -> dict:
        sales = boss.sales_periods(self.orders, self.now)
        return {'period': period, 'currency': 'AED', **sales[period], 'previous': sales[COMPARISONS[period]]}

    def sales_trend(self, period: str, granularity: str) -> dict:
        if (period == 'today') != (granularity == 'hour'):
            raise serializers.ValidationError('Use hour for today and day for week or month.')
        return {'period': period, 'granularity': granularity, 'currency': 'AED',
                'points': sales_series(self.scope.branch_id, self.orders, self.now)[period]}

    def money_due(self, aging: bool) -> dict:
        totals = boss.receivable_totals(self.orders, self.now)
        buckets = totals.pop('aging')
        if aging:
            totals['aging'] = dict(zip(('0-7 days', '8-30 days', 'Over 30 days'), buckets, strict=True))
        return {'currency': 'AED', **totals}

    def customers_summary(self) -> dict:
        branch, now = self.scope.branch_id, self.now
        start = compared_periods(now)['month'][0][0]
        return {
            'period': 'month',
            'served': self.orders.filter(created_at__gte=start).values('customer_id').distinct().count(),
            'returning': boss.returning_customers(self.orders, start),
            **boss.customer_counts(branch, now),
        }

    def orders_backlog(self) -> dict:
        collected = self.orders.filter(ready_at__gte=F('created_at'), collected_at__isnull=False)
        since = compared_periods(self.now)['month'][0][0]
        duration = collected.filter(collected_at__gte=since, collected_at__lt=self.now).aggregate(
            duration=Avg(F('ready_at') - F('created_at')))['duration']
        return {**boss.shop_totals(self.orders, self.now),
                'month_average_hours_to_ready_on_collected_orders': round(duration.total_seconds() / 3600, 1)
                if duration is not None else None}

    def staff_activity(self, period: str) -> dict:
        start, end = compared_periods(self.now)[period][0]
        intake = self.orders.filter(created_at__gte=start, created_at__lt=end)
        changes = OrderStatusHistory.objects.filter(order__in=self.orders, changed_at__gte=start, changed_at__lt=end)
        return {'period': period, 'orders_taken': intake.count(),
                'staff_taking_orders': intake.values('created_by_id').distinct().count(),
                **changes.aggregate(marked_ready=Count('pk', filter=Q(status=Order.Status.READY)),
                                    marked_collected=Count('pk', filter=Q(status=Order.Status.COLLECTED))),
                'driver_activity': 'Unavailable in this release.'}

    def software_facts(self) -> dict:
        return {'facts': Path(__file__).with_name('software-facts.md').read_text(encoding='utf-8').strip()}


@dataclass(frozen=True)
class Tool:
    function: Callable
    description: str
    fields: dict

    def schema(self) -> dict:
        return {'type': 'object', 'properties': self.fields, 'required': list(self.fields), 'additionalProperties': False}

    def validate(self, args: dict) -> None:
        if not isinstance(args, dict) or args.keys() != self.fields.keys():
            raise serializers.ValidationError('Supply only the listed tool arguments.')
        for name, spec in self.fields.items():
            value = args[name]
            if spec['type'] == 'boolean' and type(value) is bool:
                continue
            if spec['type'] == 'string' and isinstance(value, str) and (
                value in spec['enum'] if 'enum' in spec else 0 < len(value.strip()) <= spec['maxLength']
            ):
                continue
            raise serializers.ValidationError({name: 'Invalid tool argument.'})


PERIOD = {'type': 'string', 'enum': PERIODS}
TOOLS = {
    'sales_summary': Tool(Metrics.sales_summary, 'Boss sales, payments and comparison for the current period.',
                          {'period': PERIOD}),
    'sales_trend': Tool(Metrics.sales_trend, 'Boss chart: today by hour, trailing 7 or 30 shop days by day.',
                        {'period': PERIOD, 'granularity': {'type': 'string', 'enum': ('hour', 'day')}}),
    'money_due': Tool(Metrics.money_due, 'Open balances and optional aging buckets.', {'aging': {'type': 'boolean'}}),
    'customers_summary': Tool(Metrics.customers_summary, 'Month-to-date served, new, returning and lapsed counts.', {}),
    'orders_backlog': Tool(Metrics.orders_backlog, 'Production, ready, stale and recorded turnaround.', {}),
    'staff_activity': Tool(Metrics.staff_activity, 'Aggregate intake and status activity for a shop period.',
                           {'period': PERIOD}),
    'software_facts': Tool(Metrics.software_facts, 'Read the software and operations runbook.', {}),
}


def run_tool(name: str, arguments: dict, user, scope: Scope) -> dict:
    tool = TOOLS.get(name)
    outcome = 'invalid'
    try:
        if tool is None:
            raise serializers.ValidationError('That tool is unavailable.')
        tool.validate(arguments)
        outcome = 'failed'
        with snapshot():
            now = timezone.localtime()
            result = {**scope.coverage(now), 'data': tool.function(Metrics(scope, now), **arguments)}
        outcome = 'ok'
        return result
    except serializers.ValidationError:
        outcome = 'invalid'
        raise
    finally:
        audit_tool(name if tool else 'unknown', user, scope, outcome)


def audit_tool(name: str, user, scope: Scope, outcome: str) -> None:
    ToolAudit.objects.create(name=name, user=user, scope=scope.audit_scope, outcome=outcome)
