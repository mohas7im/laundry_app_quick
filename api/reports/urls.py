from django.urls import path

from .dashboard_views import OwnerDashboardListView, OwnerDashboardView
from .owner_views import OwnerCustomersView, OwnerReceivablesView, OwnerShopNowView, OwnerSummaryView
from .views import DailySummaryView, DashboardView, OrdersExportView

urlpatterns = [
    path('dashboard/', DashboardView.as_view(), name='dashboard'),
    path('reports/daily/', DailySummaryView.as_view(), name='report-daily'),
    path('reports/orders.csv', OrdersExportView.as_view(), name='report-orders-csv'),
    # the owner's reports: every branch, the Owner role only
    path('owner/dashboard/', OwnerDashboardView.as_view(), name='owner-dashboard'),
    path('owner/dashboard/<str:group>/', OwnerDashboardListView.as_view(), name='owner-dashboard-list'),
    path('owner/summary/', OwnerSummaryView.as_view(), name='owner-summary'),
    path('owner/receivables/', OwnerReceivablesView.as_view(), name='owner-receivables'),
    path('owner/customers/', OwnerCustomersView.as_view(), name='owner-customers'),
    path('owner/shop-now/', OwnerShopNowView.as_view(), name='owner-shop-now'),
]
