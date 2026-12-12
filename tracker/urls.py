from django.urls import path

from . import api, views


app_name = "tracker"

urlpatterns = [
    path("dashboard/", views.dashboard, name="dashboard"),
    path("orders/<str:figjam_id>/", views.order_detail, name="order_detail"),
    path("api/v1/flowgear/orders/", api.ingest_orders, name="ingest_orders"),
    path("api/v1/flowgear/invoices/", api.ingest_invoices, name="ingest_invoices"),
]
