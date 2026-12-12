from django.utils import timezone
from rest_framework.exceptions import NotFound

from accounts.access import IsOwner
from common.pagination import Pagination
from customers.models import Customer

from .dashboard_queries import dashboard, dashboard_list
from .owner_views import OwnerReportView
from .queries import money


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
        if group not in (*Customer.Type.values, 'new', 'lapsed'):
            raise NotFound('Dashboard list not found.')

        paginator = DashboardPagination()
        rows = paginator.paginate_queryset(dashboard_list(branch_id, timezone.localtime(), group), request)
        if group in Customer.Type.values:
            rows = [{'id': str(row['customer_id']), 'name': row['name'],
                     'amount': money(row['amount']), 'bills': row['bills']} for row in rows]
        else:
            rows = [{'id': str(row['id']), 'name': row['name'],
                     'date': timezone.localtime(row['date']).isoformat()} for row in rows]
        return paginator.get_paginated_response(rows).data
