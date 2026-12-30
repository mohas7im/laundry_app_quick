"""
The customer page (Customers -> a customer): their figures and payments.

Orders and payments are the ACTIVE branch's, like the order list. What the customer owes is
over every branch, like the balance in the customer list and what Settle takes: a customer can
drop off anywhere and pays the business once. `due_other_branches` says how much of it is elsewhere.
"""
from decimal import Decimal

from django.db.models import Avg, Count, F, Max, Min, Q, Sum
from django.shortcuts import get_object_or_404
from django.utils import timezone
from rest_framework import generics, serializers
from rest_framework.views import APIView

from accounts.access import branch_permission, get_active_branch_id
from common.results import BaseResult
from customers.models import Customer
from masters.models import CommonMaster
from masters.registry import PAYMENT_METHOD
from .models import Order, OrderLine, Payment
from .payments import outstanding_orders
from .pricing import money


POPULAR_ITEMS = 5


def popular_items(customer: Customer, branch_id) -> list[dict]:
    """What they bring most, by orders (kilos and pieces cannot be added up)."""
    rows = (OrderLine.objects.filter(order__customer=customer, order__branch_id=branch_id)
            .exclude(order__status=Order.Status.CANCELLED).values('item_name')
            .annotate(orders=Count('order', distinct=True)).order_by('-orders', 'item_name'))
    return list(rows[:POPULAR_ITEMS])


def customer_summary(customer: Customer, branch_id) -> dict:
    """The figures at the top of the customer page. Cancelled orders are left out (only counted)."""
    orders = Order.objects.filter(customer=customer, branch_id=branch_id)
    live = ~Q(status=Order.Status.CANCELLED)
    figures = orders.aggregate(
        orders=Count('pk', filter=live),
        cancelled=Count('pk', filter=~live),
        workshop=Count('pk', filter=Q(status=Order.Status.RECEIVED)),
        ready=Count('pk', filter=Q(status=Order.Status.READY)),
        ordered=Sum('total', filter=live),
        paid=Sum('paid_amount', filter=live),
        average=Avg('total', filter=live),
        first=Min('created_at', filter=live),
        last=Max('created_at', filter=live),
    )
    due = outstanding_orders(customer)
    here = Q(branch_id=branch_id)
    owed = due.aggregate(all=Sum(F('total') - F('paid_amount')),
                         here=Sum(F('total') - F('paid_amount'), filter=here), bills=Count('pk', filter=here))
    zero = Decimal('0')
    balance, balance_here = owed['all'] or zero, owed['here'] or zero
    first, last = figures['first'], figures['last']
    visits = figures['orders'] - 1
    return {
        'orders': figures['orders'],
        'cancelled_orders': figures['cancelled'],
        'in_workshop': figures['workshop'],
        'ready': figures['ready'],
        'total_ordered': str(money(figures['ordered'] or zero)),
        'total_paid': str(money(figures['paid'] or zero)),
        'average_order': str(money(figures['average'] or zero)),
        'balance': str(money(balance)),
        'due_other_branches': str(money(balance - balance_here)),
        'unpaid_orders': owed['bills'],
        'first_order_at': first,
        'last_order_at': last,
        'days_since_last_order': None if last is None else (timezone.localdate() - timezone.localtime(last).date()).days,
        # on average, an order every … days (from the first to the last order)
        'days_between_orders': round((last - first).days / visits) if visits > 0 else None,
        'popular_items': popular_items(customer, branch_id),
    }


class CustomerSummaryView(APIView):
    """GET /api/customers/<id>/summary/ (customers.view + orders.view)."""

    permission_classes = [branch_permission('customers.view', 'orders.view')]

    def get(self, request, customer_id):
        customer = get_object_or_404(Customer, pk=customer_id)
        data = customer_summary(customer, get_active_branch_id(request))
        return BaseResult.ok(data, 'Customer summary retrieved successfully.').to_response()


class CustomerPaymentSerializer(serializers.ModelSerializer):
    method_name = serializers.SerializerMethodField()
    order_number = serializers.CharField(source='order.number')
    received_by_name = serializers.CharField(source='received_by.full_name')

    class Meta:
        model = Payment
        fields = ['id', 'kind', 'amount', 'method', 'method_name', 'reason', 'order', 'order_number',
                  'received_by_name', 'created_at']

    def get_method_name(self, payment: Payment) -> str:
        return self.context['method_names'].get(payment.method, payment.method)


class CustomerPaymentsView(generics.ListAPIView):
    """GET /api/customers/<id>/payments/ - payments and refunds at the active branch, newest first (payments.view)."""

    permission_classes = [branch_permission('customers.view', 'payments.view')]
    serializer_class = CustomerPaymentSerializer

    def get_queryset(self):
        customer = get_object_or_404(Customer, pk=self.kwargs['customer_id'])
        return (Payment.objects.filter(order__customer=customer, order__branch_id=get_active_branch_id(self.request))
                .select_related('order', 'received_by').order_by('-created_at'))

    def get_serializer_context(self):
        names = dict(CommonMaster.of(PAYMENT_METHOD).values_list('code', 'name'))
        return {**super().get_serializer_context(), 'method_names': names}

    def list(self, request, *args, **kwargs):
        data = super().list(request, *args, **kwargs).data
        return BaseResult.ok(data, 'Payments retrieved successfully.').to_response()
