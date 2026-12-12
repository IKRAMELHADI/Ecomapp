from django.urls import path
from orders.routers import order

urlpatterns=[path("v1/orders",order.create_order),path("v1/orders",order.list_orders),path("v1/orders/<str:order_id>",order.get_order),
             path("openapi.json",order.openapi)]
handler404=order.not_found
handler500=order.server_error
