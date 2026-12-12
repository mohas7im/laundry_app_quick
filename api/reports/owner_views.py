"""
The owner's reports: GET only, for the owner only (accounts.access.IsOwner).
Every branch by default; ?branch=<branch id> narrows them to one.

Each report is read from one snapshot of the database (see `snapshot`), so the figures
in one answer always agree with each other, even while orders and payments come in.
"""
import uuid
from contextlib import contextmanager
from datetime import timedelta

from django.db import connection, transaction
from django.utils import timezone
from rest_framework import serializers
from rest_framework.views import APIView

from accounts.access import IsOwner
from branches.models import Branch
from common.pagination import Pagination
from common.results import BaseResult
from . import owner_queries as oq
from .views import _day

MAX_RANGE_DAYS = 366
MIN_YEAR, MAX_YEAR = 2000, 2100  # a typing slip like year 9999 gets a plain error, not a crash


@contextmanager
def snapshot():
    """
    Every query inside sees the database as it was at one moment, and cannot write
    (PostgreSQL: a REPEATABLE READ, READ ONLY transaction). Readers never block the counter.

    It must be the outermost transaction, or the isolation level cannot be set. `durable=True`
    makes Django enforce that: inside any other open transaction this raises RuntimeError, so
    the snapshot can never be skipped silently in the running app. The one transaction Django
    lets a durable block sit inside is the one its test runner wraps around each TestCase;
    only there is the isolation step left out (SnapshotTests covers the real path).
    """
    inside_test_transaction = connection.in_atomic_block
    with transaction.atomic(durable=True):
        if not inside_test_transaction:
            with connection.cursor() as cursor:
                cursor.execute('SET TRANSACTION ISOLATION LEVEL REPEATABLE READ, READ ONLY')  # fixed text, no input
                # PostgreSQL takes the snapshot at the first query, not at the line above. Take it
                # here, so that "now" and everything else a report does comes after that moment.
                cursor.execute('SELECT 1')
        yield


def _branch_id(request):
    """The ?branch= to report on. None = every branch: only when the parameter is not sent at all."""
    sent = request.query_params.getlist('branch')
    if not sent:
        return None
    try:
        branch = Branch.objects.filter(pk=uuid.UUID(sent[0])).first() if len(sent) == 1 else None
    except ValueError:
        branch = None
    if branch is None:
        raise serializers.ValidationError({'branch': 'Branch not found. Send one branch, or none for every branch.'})
    return branch.id


def _range(request, branch_id):
    """The custom report of ?from=&to= (both needed), or None when they are not sent."""
    params = request.query_params
    if 'from' not in params and 'to' not in params:
        return None
    for name in ('from', 'to'):
        if len(params.getlist(name)) != 1 or not params[name]:
            raise serializers.ValidationError({name: 'Give one start date and one end date.'})
    first, last = _day(request, 'from'), _day(request, 'to')
    for name, day in (('from', first), ('to', last)):
        if not MIN_YEAR <= day.year <= MAX_YEAR:
            raise serializers.ValidationError({name: f'Use a date between {MIN_YEAR} and {MAX_YEAR}.'})
    if last < first:
        raise serializers.ValidationError({'to': 'The end date is before the start date.'})
    if (last - first).days + 1 > MAX_RANGE_DAYS:  # both days are in the report
        raise serializers.ValidationError({'to': 'Report at most one year (366 days) at a time.'})
    return {**oq.totals(branch_id, first, last), 'daily': oq.daily_sales(branch_id, first, last)}


class OwnerReportView(APIView):
    """One owner report: owner only, GET only, built by `report()` inside one snapshot."""

    permission_classes = [IsOwner]
    message = ''

    def get(self, request, **kwargs):
        with snapshot():
            data = self.report(request, _branch_id(request))
        return BaseResult.ok(data, self.message).to_response()


class OwnerSummaryView(OwnerReportView):
    """
    GET /api/owner/summary/ — sales today, this week and this month so far, each with the
    same elapsed time of the period before (`previous`), and the last 30 days day by day.
    ?from=YYYY-MM-DD&to=YYYY-MM-DD adds `range`: the same totals and days for those dates.
    """

    message = 'Sales summary retrieved successfully.'

    def report(self, request, branch_id):
        now = timezone.localtime()  # shop time
        today = now.date()
        return {
            'date': today.isoformat(),
            **oq.summary(branch_id, now),
            'last_30_days': oq.daily_sales(branch_id, today - timedelta(days=29), today, before=now),
            'range': _range(request, branch_id),
        }


class OwnerReceivablesView(OwnerReportView):
    """
    GET /api/owner/receivables/ — money still owed: totals, company / individual, by age,
    orders collected without full payment, and who owes it (biggest first).
    ?page_number=&page_size= pages the customer list.
    """

    message = 'Money owed retrieved successfully.'

    def report(self, request, branch_id):
        data = oq.receivables(branch_id, timezone.now())
        pager = Pagination()
        page = pager.paginate_queryset(data['by_customer'], request)  # None: no page asked for, send them all
        if page is not None:
            data['by_customer'] = pager.get_paginated_response(page).data
        return data


class OwnerCustomersView(OwnerReportView):
    """GET /api/owner/customers/ — new customers this month, lapsed customers, this month's top customers."""

    message = 'Customer report retrieved successfully.'

    def report(self, request, branch_id):
        return oq.customers(branch_id, timezone.localdate(), timezone.now())


class OwnerShopNowView(OwnerReportView):
    """GET /api/owner/shop-now/ — orders in production, ready to collect, and ready for over 7 days."""

    message = 'Shop status retrieved successfully.'

    def report(self, request, branch_id):
        return oq.shop_now(branch_id, timezone.now())
