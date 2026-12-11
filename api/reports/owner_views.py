"""
The owner's reports: GET only, for the owner only (accounts.access.IsOwner).
Every branch by default; ?branch=<branch id> narrows them to one.
"""
import uuid
from datetime import timedelta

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


class OwnerSummaryView(APIView):
    """
    GET /api/owner/summary/ — sales today, this week and this month so far, each with the
    period it is compared with, and the last 30 days day by day.
    ?from=YYYY-MM-DD&to=YYYY-MM-DD adds `range`: the same totals and days for those dates.
    """

    permission_classes = [IsOwner]

    def get(self, request):
        branch_id, today = _branch_id(request), timezone.localdate()
        data = {
            'date': today.isoformat(),
            **oq.summary(branch_id, today),
            'last_30_days': oq.daily_sales(branch_id, today - timedelta(days=29), today),
            'range': _range(request, branch_id),
        }
        return BaseResult.ok(data, 'Sales summary retrieved successfully.').to_response()


class OwnerReceivablesView(APIView):
    """
    GET /api/owner/receivables/ — money still owed: totals, company / individual, by age,
    orders collected without full payment, and who owes it (biggest first).
    ?page_number=&page_size= pages the customer list.
    """

    permission_classes = [IsOwner]

    def get(self, request):
        data = oq.receivables(_branch_id(request), timezone.now())
        pager = Pagination()
        page = pager.paginate_queryset(data['by_customer'], request)  # None: no page asked for, send them all
        if page is not None:
            data['by_customer'] = pager.get_paginated_response(page).data
        return BaseResult.ok(data, 'Money owed retrieved successfully.').to_response()


class OwnerCustomersView(APIView):
    """GET /api/owner/customers/ — new customers this month, lapsed customers, this month's top customers."""

    permission_classes = [IsOwner]

    def get(self, request):
        data = oq.customers(_branch_id(request), timezone.localdate(), timezone.now())
        return BaseResult.ok(data, 'Customer report retrieved successfully.').to_response()


class OwnerShopNowView(APIView):
    """GET /api/owner/shop-now/ — orders in production, ready to collect, and ready for over 7 days."""

    permission_classes = [IsOwner]

    def get(self, request):
        data = oq.shop_now(_branch_id(request), timezone.now())
        return BaseResult.ok(data, 'Shop status retrieved successfully.').to_response()
