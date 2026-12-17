from django.urls import path
from orders.routers import customers, order
from orders.supervision import probe

urlpatterns=[path(name,probe) for name in ("health","ready","metrics")] + [path("v1/orders",order.collection),path("v1/orders/<str:order_id>",order.get_order),
             path("v1/orders/<str:order_id>/status",order.change_status),
             path("v1/customers", customers.register),
             path("openapi.json",order.openapi)]
handler404=order.not_found
handler500=order.server_error
