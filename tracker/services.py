from collections import defaultdict
from decimal import Decimal

from django.utils import timezone


ZERO = Decimal("0")


def reconcile_order(order, as_of=None):
    """Return report-ready reconciliation data for one prefetched order."""
    as_of = as_of or timezone.localdate()
    invoices = list(order.invoices.all())

    supplied = defaultdict(lambda: ZERO)
    invoiced = defaultdict(lambda: ZERO)
    credited = defaultdict(lambda: ZERO)

    for invoice in invoices:
        for invoice_line in invoice.lines.all():
            product_id = invoice_line.product_id
            invoiced[product_id] += invoice_line.invoiced_quantity
            credited[product_id] += invoice_line.credited_quantity
            supplied[product_id] += max(
                invoice_line.invoiced_quantity
                - invoice_line.credited_quantity,
                ZERO,
            )

    line_results = []
    fully_supplied_count = 0
    part_supplied_count = 0
    not_supplied_count = 0
    credited_back_count = 0

    for line in order.lines.all():
        net_quantity = supplied[line.product_id]
        invoiced_quantity = invoiced[line.product_id]
        credited_quantity = credited[line.product_id]

        if net_quantity >= line.ordered_quantity:
            outcome = "fully_supplied"
            outcome_label = "Fully supplied"
            fully_supplied_count += 1
        elif net_quantity > ZERO:
            outcome = "part_supplied"
            outcome_label = "Part supplied"
            part_supplied_count += 1
        elif invoiced_quantity > ZERO and credited_quantity > ZERO:
            outcome = "credited_back"
            outcome_label = "Credited back"
            credited_back_count += 1
        else:
            outcome = "not_supplied"
            outcome_label = "Not supplied"
            not_supplied_count += 1

        line_results.append(
            {
                "code": line.product.code,
                "product": line.product.name,
                "ordered": line.ordered_quantity,
                "invoiced": invoiced_quantity,
                "credited": credited_quantity,
                "supplied": net_quantity,
                "outcome": outcome,
                "outcome_label": outcome_label,
            }
        )

    first_invoice = min(
        invoices,
        key=lambda item: item.processed_at,
        default=None,
    )

    if first_invoice:
        lead_days = max(
            (first_invoice.processed_at.date() - order.synced_at.date()).days,
            0,
        )
    else:
        lead_days = None

    waiting_days = max((as_of - order.synced_at.date()).days, 0)
    has_lines = bool(line_results)
    is_fully_supplied = bool(invoices) and has_lines and (
        fully_supplied_count == len(line_results)
    )

    if not invoices:
        fulfilment = "awaiting_invoice"
        fulfilment_label = "Awaiting invoice"
    elif is_fully_supplied:
        fulfilment = "fully_supplied"
        fulfilment_label = "Fully supplied"
    else:
        fulfilment = "shortfall"
        labels = []
        missing_total = not_supplied_count + credited_back_count
        if missing_total:
            labels.append(f"{missing_total} not supplied")
        if part_supplied_count:
            labels.append(f"{part_supplied_count} part")
        fulfilment_label = " · ".join(labels) or "Shortfall"

    return {
        "order": order,
        "first_invoice": first_invoice,
        "invoice_count": len(invoices),
        "lead_days": lead_days,
        "waiting_days": waiting_days,
        "fulfilment": fulfilment,
        "fulfilment_label": fulfilment_label,
        "is_fully_supplied": is_fully_supplied,
        "line_results": line_results,
        "fully_supplied_count": fully_supplied_count,
        "part_supplied_count": part_supplied_count,
        "not_supplied_count": not_supplied_count,
        "credited_back_count": credited_back_count,
    }


def build_dashboard(orders, as_of=None):
    as_of = as_of or timezone.localdate()
    rows = [reconcile_order(order, as_of=as_of) for order in orders]

    invoiced = [row for row in rows if row["first_invoice"]]
    awaiting = [row for row in rows if not row["first_invoice"]]
    fully_supplied = [row for row in invoiced if row["is_fully_supplied"]]
    shortfall = [row for row in invoiced if not row["is_fully_supplied"]]

    lead_values = [row["lead_days"] for row in invoiced]
    average_lead = (
        round(sum(lead_values) / len(lead_values), 1)
        if lead_values
        else 0
    )

    return {
        "as_of": as_of,
        "orders_received": len(rows),
        "invoiced_count": len(invoiced),
        "average_lead_days": average_lead,
        "products_supplied_in_full": sum(
            row["fully_supplied_count"] for row in invoiced
        ),
        "products_not_supplied": sum(
            row["not_supplied_count"] + row["credited_back_count"]
            for row in invoiced
        ),
        "products_part_supplied": sum(
            row["part_supplied_count"] for row in invoiced
        ),
        "fully_supplied_count": len(fully_supplied),
        "shortfall_count": len(shortfall),
        "awaiting_count": len(awaiting),
        "longest_wait_days": max(
            (row["waiting_days"] for row in awaiting),
            default=0,
        ),
        "invoiced_rows": sorted(
            invoiced,
            key=lambda row: row["first_invoice"].processed_at,
            reverse=True,
        ),
        "awaiting_rows": sorted(
            awaiting,
            key=lambda row: row["waiting_days"],
            reverse=True,
        ),
    }
