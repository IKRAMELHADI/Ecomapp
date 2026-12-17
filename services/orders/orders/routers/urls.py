from django.urls import path
from orders.routers import customer_accounts, order
from orders.supervision import probe

urlpatterns=[path(name,probe) for name in ("health","ready","metrics")] + [path("v1/orders",order.collection),path("v1/orders/<str:order_id>",order.get_order),
             path("internal/customer/register", customer_accounts.register),
             path("internal/customer/login", customer_accounts.login),
             path("openapi.json",order.openapi)]
handler404=order.not_found
handler500=order.server_error
