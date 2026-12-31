from collections.abc import Callable
from dataclasses import dataclass
from datetime import date, datetime
from pathlib import Path
from uuid import UUID

from django.db.models import Avg, Count, Exists, F, OuterRef, Q, QuerySet
from django.utils import timezone
from rest_framework.exceptions import NotFound, ValidationError

from branches.models import Branch
from customers.models import Customer
from orders.models import Order, OrderStatusHistory
from reports import dashboard_queries as boss
from reports.dashboard_charts import sales_series
from reports.owner_queries import _orders, compared_periods
from reports.owner_views import snapshot

from .catalogue_reads import price_list, services
from .customer_reads import customer_profile, find_customers, lapsed_customers, money_due_by_customer, top_customers
from .models import ToolAudit
from .order_reads import find_orders, order_detail
from .pages import PAGE
from .period_report import PAST_PERIODS, bounds, period_report
from .staff_reads import staff_performance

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
    def all_orders(self) -> QuerySet:
        orders = Order.objects.filter(created_at__lt=self.now)
        return orders.filter(branch_id=self.scope.branch_id) if self.scope.branch_id is not None else orders

    @property
    def orders(self) -> QuerySet:
        return _orders(self.scope.branch_id).filter(created_at__lt=self.now)

    def sales_summary(self, period: str) -> dict:
        sales = boss.sales_periods(self.orders, self.now)
        return {'period': period, 'currency': 'AED', **sales[period], 'previous': sales[COMPARISONS[period]]}

    def sales_trend(self, period: str, granularity: str) -> dict:
        if (period == 'today') != (granularity == 'hour'):
            raise ValidationError('Use hour for today and day for week or month.')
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
        start, end = bounds(period, self.now)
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
    optional: tuple[str, ...] = ()

    def schema(self) -> dict:
        return object_schema(self.fields, [key for key in self.fields if key not in self.optional])

    def validate(self, args: dict) -> None:
        if not valid_value(args, self.schema()):
            raise ValidationError('Supply only the listed tool arguments and use the specified types.')

    def summary(self, args: dict) -> dict:
        return argument_summary(args, self.fields)


def object_schema(fields: dict, required: list[str]) -> dict:
    return {'type': 'object', 'properties': fields, 'required': required, 'additionalProperties': False}


def valid_value(value: object, spec: dict) -> bool:
    match spec['type']:
        case 'object':
            fields = spec['properties']
            return (isinstance(value, dict) and value.keys() <= fields.keys() and
                    value.keys() >= set(spec['required']) and
                    all(valid_value(item, fields[key]) for key, item in value.items()))
        case 'boolean':
            return type(value) is bool
        case 'integer':
            return type(value) is int and spec['minimum'] <= value <= spec['maximum']
        case 'string':
            if 'enum' in spec:
                return isinstance(value, str) and value in spec['enum']
            if not isinstance(value, str) or not value.strip() or len(value) > spec['maxLength']:
                return False
            if '\x00' in value or any('\ud800' <= char <= '\udfff' for char in value):
                return False
            try:
                if spec.get('format') == 'uuid':
                    return str(UUID(value)) == value.lower()
                if spec.get('format') == 'date':
                    return date.fromisoformat(value).isoformat() == value
            except ValueError:
                return False
            return True
    return False


def argument_summary(args: dict, fields: dict) -> dict:
    result = {}
    for key, value in args.items():
        spec = fields[key]
        if spec['type'] == 'object':
            result[key] = argument_summary(value, spec['properties'])
        elif spec['type'] in ('boolean', 'integer') or 'enum' in spec or spec.get('format') == 'date':
            result[key] = value
        else:
            result[key] = 'provided'
    return result


PERIOD = {'type': 'string', 'enum': PERIODS}
ANY_PERIOD = {'type': 'string', 'enum': (*PERIODS, *PAST_PERIODS)}
ID = {'type': 'string', 'format': 'uuid', 'maxLength': 36}
DATE = {'type': 'string', 'format': 'date', 'maxLength': 10}
QUERY = {'type': 'string', 'maxLength': 120}


def choices(*values: str) -> dict:
    return {'type': 'string', 'enum': values}


ORDER_FILTERS = object_schema({
    'status': choices(*Order.Status.values), 'from_date': DATE, 'to_date': DATE,
    'customer': ID, 'branch': QUERY, 'overdue': {'type': 'boolean'},
}, [])
TOOLS = {
    'period_report': Tool(period_report, 'Complete report for any shop dates, both days included: sales, orders, paid, still '
                          'unpaid, money received by method, weeks, days, services, companies and individuals, top '
                          'customers and the period before. Use it for every statement, named month, past date, yesterday, '
                          'last week, last month and for comparing two periods (one call for each).',
                          {'from_date': DATE, 'to_date': DATE}),
    'sales_summary': Tool(Metrics.sales_summary, 'Boss sales, payments and comparison for the running day, week or month only.',
                          {'period': PERIOD}),
    'sales_trend': Tool(Metrics.sales_trend, 'Boss chart: today by hour, trailing 7 or 30 shop days by day.',
                        {'period': PERIOD, 'granularity': {'type': 'string', 'enum': ('hour', 'day')}}),
    'money_due': Tool(Metrics.money_due, 'Open balances and optional aging buckets.', {'aging': {'type': 'boolean'}}),
    'customers_summary': Tool(Metrics.customers_summary, 'Month-to-date served, new, returning and lapsed counts.', {}),
    'orders_backlog': Tool(Metrics.orders_backlog, 'Production, ready, stale and recorded turnaround.', {}),
    'staff_activity': Tool(Metrics.staff_activity, 'Aggregate intake and status activity for a shop period.',
                           {'period': ANY_PERIOD}),
    'software_facts': Tool(Metrics.software_facts, 'Read the software and operations runbook.', {}),
    'find_customers': Tool(find_customers, 'Search name, company name or phone. Returns contact and order totals.',
                           {'query': QUERY, 'type': choices(*Customer.Type.values), 'page_number': PAGE},
                           ('type', 'page_number')),
    'customer_profile': Tool(customer_profile, 'Read the profile and first pages of recent orders, payments, notes and '
                             'address. Select a section and page_number to continue.',
                             {'customer_id': ID, 'section': choices('orders', 'payments', 'notes', 'address'),
                              'page_number': PAGE}, ('section', 'page_number')),
    'top_customers': Tool(top_customers, 'Rank by invoiced spend, order count or open balance on orders in the period.',
                          {'period': ANY_PERIOD, 'by': choices('spend', 'orders', 'balance'), 'page_number': PAGE},
                          ('by', 'page_number')),
    'lapsed_customers': Tool(lapsed_customers, 'Customers whose last non-cancelled order is at least days old.',
                             {'days': {'type': 'integer', 'minimum': 1, 'maximum': 36500}, 'page_number': PAGE},
                             ('page_number',)),
    'money_due_by_customer': Tool(money_due_by_customer, 'Customers with open balances, oldest unpaid order first.',
                                  {'aging': {'type': 'boolean'}, 'page_number': PAGE}, ('page_number',)),
    'find_orders': Tool(find_orders, 'Search by status, inclusive Dubai order dates, customer UUID, branch UUID/name/code, or '
                        'overdue (received and past ready-by). Branch only narrows the current scope.',
                        {'filters': ORDER_FILTERS, 'page_number': PAGE}, ('filters', 'page_number')),
    'order_detail': Tool(order_detail, 'Read the order and first pages of items, history, payments, upcharges and notes. '
                         'Select a section and page_number to continue.',
                         {'order_id': ID, 'section': choices('items', 'history', 'payments', 'upcharges', 'notes'),
                          'page_number': PAGE}, ('section', 'page_number')),
    'staff_performance': Tool(staff_performance, 'Named intake, status changes, cash, discounts, edits and cash-up.',
                              {'period': ANY_PERIOD, 'page_number': PAGE}, ('page_number',)),
    'price_list': Tool(price_list, 'Catalogue prices in AED, optionally for one price list or item name. '
                       'Use section lists for the names and IDs of price lists.',
                       {'price_list_id': ID, 'query': QUERY, 'section': choices('prices', 'lists'), 'page_number': PAGE},
                       ('price_list_id', 'query', 'section', 'page_number')),
    'services': Tool(services, 'Catalogue services and configured ready days.', {'page_number': PAGE}, ('page_number',)),
}


def run_tool(name: str, arguments: dict, user, scope: Scope) -> dict:
    tool = TOOLS.get(name)
    outcome = 'invalid'
    summary = {}
    try:
        if tool is None:
            raise ValidationError('That tool is unavailable.')
        tool.validate(arguments)
        summary = tool.summary(arguments)
        outcome = 'failed'
        with snapshot():
            now = timezone.localtime()
            result = {**scope.coverage(now), 'data': tool.function(Metrics(scope, now), **arguments)}
        outcome = 'ok'
        return result
    except NotFound:
        outcome = 'not_found'
        raise
    except ValidationError:
        outcome = 'invalid'
        raise
    finally:
        audit_tool(name if tool else 'unknown', user, scope, outcome, summary)


def audit_tool(name: str, user, scope: Scope, outcome: str, summary: dict | None = None) -> None:
    ToolAudit.objects.create(name=name, user=user, scope=scope.audit_scope, outcome=outcome,
                             arguments_summary=summary or {})
