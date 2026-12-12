import json
import secrets
from datetime import datetime, time
from decimal import Decimal, InvalidOperation

from django.conf import settings
from django.db import transaction
from django.http import JsonResponse
from django.utils import timezone
from django.utils.dateparse import parse_date, parse_datetime
from django.views.decorators.csrf import csrf_exempt
from django.views.decorators.http import require_POST

from .models import (
    Customer,
    IntegrationLog,
    Invoice,
    InvoiceLine,
    Order,
    OrderLine,
    Product,
)


def _error(message, status=400):
    return JsonResponse({"ok": False, "error": message}, status=status)


def _authorised(request):
    configured_key = settings.FLOWGEAR_API_KEY
    supplied_key = request.headers.get("X-Flowgear-Key", "")
    return bool(configured_key) and secrets.compare_digest(
        supplied_key,
        configured_key,
    )


def _payload(request):
    try:
        return json.loads(request.body.decode("utf-8"))
    except (UnicodeDecodeError, json.JSONDecodeError) as error:
        raise ValueError("The request body must be valid UTF-8 JSON.") from error


def _timestamp(value, field_name):
    parsed = parse_datetime(str(value))
    if parsed is None:
        parsed_date = parse_date(str(value))
        if parsed_date:
            parsed = datetime.combine(parsed_date, time.min)
    if parsed is None:
        raise ValueError(f"{field_name} must be an ISO date or datetime.")
    if timezone.is_naive(parsed):
        parsed = timezone.make_aware(parsed)
    return parsed


def _decimal(value, field_name):
    try:
        return Decimal(str(value or 0))
    except InvalidOperation as error:
        raise ValueError(f"{field_name} must be numeric.") from error


def _integration_log(payload, entity_type, record_count):
    request_id = str(payload.get("request_id", "")).strip()
    if not request_id:
        raise ValueError("request_id is required for safe retries.")

    existing = IntegrationLog.objects.filter(request_id=request_id).first()
    if existing:
        return existing, True

    log = IntegrationLog.objects.create(
        request_id=request_id,
        entity_type=entity_type,
        records_received=record_count,
    )
    return log, False


@csrf_exempt
@require_POST
def ingest_orders(request):
    if not _authorised(request):
        return _error("Invalid Flowgear API key.", status=401)

    try:
        payload = _payload(request)
        orders = payload.get("orders", [])
        if not isinstance(orders, list):
            raise ValueError("orders must be a list.")

        with transaction.atomic():
            log, duplicate = _integration_log(
                payload,
                "orders",
                len(orders),
            )
            if duplicate:
                return JsonResponse(
                    {
                        "ok": True,
                        "duplicate": True,
                        "request_id": log.request_id,
                    }
                )

            for item in orders:
                customer_data = item.get("customer") or {}
                customer_code = str(customer_data.get("code", "")).strip()
                customer_name = str(customer_data.get("name", "")).strip()
                figjam_id = str(item.get("figjam_id", "")).strip()

                if not figjam_id or not customer_code or not customer_name:
                    raise ValueError(
                        "Each order requires figjam_id and customer code/name."
                    )

                customer, _ = Customer.objects.update_or_create(
                    account_code=customer_code,
                    defaults={"name": customer_name},
                )

                order, _ = Order.objects.update_or_create(
                    figjam_id=figjam_id,
                    defaults={
                        "customer": customer,
                        "synced_at": _timestamp(
                            item.get("synced_at"),
                            "synced_at",
                        ),
                        "stage": item.get("stage", Order.Stage.NOT_STARTED),
                        "raw_payload": item,
                    },
                )

                for line in item.get("lines", []):
                    product_code = str(line.get("product_code", "")).strip()
                    product_name = str(line.get("product_name", "")).strip()
                    if not product_code or not product_name:
                        raise ValueError(
                            f"Order {figjam_id} has a line without product code/name."
                        )

                    product, _ = Product.objects.update_or_create(
                        code=product_code,
                        defaults={"name": product_name},
                    )
                    OrderLine.objects.update_or_create(
                        order=order,
                        product=product,
                        defaults={
                            "ordered_quantity": _decimal(
                                line.get("ordered_quantity"),
                                "ordered_quantity",
                            ),
                            "unit_price": _decimal(
                                line.get("unit_price", 0),
                                "unit_price",
                            ),
                        },
                    )

            log.status = IntegrationLog.Status.PROCESSED
            log.processed_at = timezone.now()
            log.save(update_fields=["status", "processed_at"])

        return JsonResponse(
            {
                "ok": True,
                "request_id": log.request_id,
                "processed": len(orders),
            }
        )

    except ValueError as error:
        return _error(str(error))
    except Exception as error:
        return _error(f"Order ingestion failed: {error}", status=500)


@csrf_exempt
@require_POST
def ingest_invoices(request):
    if not _authorised(request):
        return _error("Invalid Flowgear API key.", status=401)

    try:
        payload = _payload(request)
        invoices = payload.get("invoices", [])
        if not isinstance(invoices, list):
            raise ValueError("invoices must be a list.")

        with transaction.atomic():
            log, duplicate = _integration_log(
                payload,
                "invoices",
                len(invoices),
            )
            if duplicate:
                return JsonResponse(
                    {
                        "ok": True,
                        "duplicate": True,
                        "request_id": log.request_id,
                    }
                )

            for item in invoices:
                figjam_id = str(item.get("figjam_id", "")).strip()
                invoice_number = str(item.get("invoice_number", "")).strip()
                if not figjam_id or not invoice_number:
                    raise ValueError(
                        "Each invoice requires invoice_number and figjam_id."
                    )

                try:
                    order = Order.objects.get(figjam_id=figjam_id)
                except Order.DoesNotExist as error:
                    raise ValueError(
                        f"Order {figjam_id} must be loaded before its invoice."
                    ) from error

                invoice, _ = Invoice.objects.update_or_create(
                    invoice_number=invoice_number,
                    defaults={
                        "order": order,
                        "processed_at": _timestamp(
                            item.get("processed_at"),
                            "processed_at",
                        ),
                        "raw_payload": item,
                    },
                )

                for line in item.get("lines", []):
                    product_code = str(line.get("product_code", "")).strip()
                    product_name = str(line.get("product_name", "")).strip()
                    if not product_code:
                        raise ValueError(
                            f"Invoice {invoice_number} has a line without product_code."
                        )

                    product, _ = Product.objects.update_or_create(
                        code=product_code,
                        defaults={"name": product_name or product_code},
                    )
                    InvoiceLine.objects.update_or_create(
                        invoice=invoice,
                        product=product,
                        defaults={
                            "invoiced_quantity": _decimal(
                                line.get("invoiced_quantity"),
                                "invoiced_quantity",
                            ),
                            "credited_quantity": _decimal(
                                line.get("credited_quantity", 0),
                                "credited_quantity",
                            ),
                        },
                    )

                order.stage = Order.Stage.INVOICED
                order.save(update_fields=["stage", "updated_at"])

            log.status = IntegrationLog.Status.PROCESSED
            log.processed_at = timezone.now()
            log.save(update_fields=["status", "processed_at"])

        return JsonResponse(
            {
                "ok": True,
                "request_id": log.request_id,
                "processed": len(invoices),
            }
        )

    except ValueError as error:
        return _error(str(error))
    except Exception as error:
        return _error(f"Invoice ingestion failed: {error}", status=500)
