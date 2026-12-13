from django.urls import include, path

from accounts.urls import auth_urlpatterns

urlpatterns = [
    path('api/owner/assistant/', include('assistant.urls')),
    path('api/auth/', include(auth_urlpatterns)),
    path('api/', include('accounts.urls')),    # /api/users/
    path('api/', include('branches.urls')),    # /api/branches/
    path('api/', include('roles.urls')),       # /api/roles/, /api/permissions/
    path('api/', include('customers.urls')),   # /api/customers/
    path('api/', include('masters.urls')),     # /api/common-masters/, /api/common-master-types/
    path('api/', include('company.urls')),     # /api/company/
    path('api/', include('reports.urls')),     # /api/dashboard/, /api/reports/…
    path('api/', include('cashier.urls')),     # /api/shifts/
    path('api/', include('orders.urls')),      # /api/orders/, /api/pos/catalogue/
    path('api/', include('catalogue.urls')),   # /api/services/, items/, price-lists/, prices/, upcharges/
]
