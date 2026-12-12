from datetime import timedelta

from django.contrib.admin.views.decorators import staff_member_required
from django.db.models import Q
from django.shortcuts import get_object_or_404, render
from django.utils import timezone
from django.utils.dateparse import parse_date

from .models import Order
from .services import build_dashboard, reconcile_order


def _order_queryset():
    return (
        Order.objects.select_related("customer")
        .prefetch_related(
            "lines__product",
            "invoices__lines__product",
        )
    )


@staff_member_required
def dashboard(request):
    today = timezone.localdate()
    default_start = today - timedelta(days=30)

    start_date = parse_date(request.GET.get("start_date", "")) or default_start
    end_date = parse_date(request.GET.get("end_date", "")) or today
    search = request.GET.get("search", "").strip()
    stage = request.GET.get("stage", "").strip()

    orders = _order_queryset().filter(
        synced_at__date__gte=start_date,
        synced_at__date__lte=end_date,
    )

    if search:
        orders = orders.filter(
            Q(figjam_id__icontains=search)
            | Q(customer__name__icontains=search)
            | Q(customer__account_code__icontains=search)
            | Q(invoices__invoice_number__icontains=search)
        ).distinct()

    if stage:
        orders = orders.filter(stage=stage)

    dashboard_data = build_dashboard(orders, as_of=end_date)

    return render(
        request,
        "tracker/dashboard.html",
        {
            "report": dashboard_data,
            "start_date": start_date,
            "end_date": end_date,
            "search": search,
            "selected_stage": stage,
            "stage_choices": Order.Stage.choices,
        },
    )


@staff_member_required
def order_detail(request, figjam_id):
    order = get_object_or_404(_order_queryset(), figjam_id=figjam_id)
    result = reconcile_order(order)
    return render(
        request,
        "tracker/order_detail.html",
        {"result": result},
    )
