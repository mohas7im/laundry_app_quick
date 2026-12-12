from django.utils import timezone
from rest_framework.exceptions import NotFound

from accounts.access import IsOwner
from common.pagination import Pagination
from customers.models import Customer

from .dashboard_queries import customer_row, dashboard, dashboard_list
from .owner_views import OwnerReportView


class OwnerDashboardView(OwnerReportView):
    permission_classes = [IsOwner]
    message = 'Owner dashboard retrieved successfully.'

    def report(self, request, branch_id) -> dict:
        return dashboard(branch_id, timezone.localtime())


class DashboardPagination(Pagination):
    always_paginate = True


class OwnerDashboardListView(OwnerReportView):
    permission_classes = [IsOwner]
    message = 'Dashboard customer list retrieved successfully.'

    def report(self, request, branch_id) -> dict:
        group = self.kwargs['group']
        if group not in (*Customer.Type.values, 'new', 'lapsed', 'debtors'):
            raise NotFound('Dashboard list not found.')

        now = timezone.localtime()
        paginator = DashboardPagination()
        rows = paginator.paginate_queryset(dashboard_list(branch_id, now, group), request)
        debtor = group in (*Customer.Type.values, 'debtors')
        return paginator.get_paginated_response(
            [customer_row(row, group, now if debtor else None) for row in rows],
        ).data
