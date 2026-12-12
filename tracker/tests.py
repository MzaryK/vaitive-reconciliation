import json
from datetime import timedelta
from decimal import Decimal

from django.test import TestCase, override_settings
from django.urls import reverse
from django.utils import timezone

from .models import Customer, Invoice, InvoiceLine, Order, OrderLine, Product
from .services import reconcile_order


class ReconciliationTests(TestCase):
    def setUp(self):
        self.customer = Customer.objects.create(
            account_code="CUST-001",
            name="Test Customer",
        )
        self.product_a = Product.objects.create(code="A", name="Product A")
        self.product_b = Product.objects.create(code="B", name="Product B")
        self.order = Order.objects.create(
            figjam_id="VPC_TEST_001",
            customer=self.customer,
            synced_at=timezone.now() - timedelta(days=2),
        )
        OrderLine.objects.create(
            order=self.order,
            product=self.product_a,
            ordered_quantity=Decimal("10"),
        )
        OrderLine.objects.create(
            order=self.order,
            product=self.product_b,
            ordered_quantity=Decimal("10"),
        )

    def test_partially_supplied_order(self):
        invoice = Invoice.objects.create(
            invoice_number="INV-001",
            order=self.order,
            processed_at=timezone.now(),
        )
        InvoiceLine.objects.create(
            invoice=invoice,
            product=self.product_a,
            invoiced_quantity=Decimal("10"),
        )
        InvoiceLine.objects.create(
            invoice=invoice,
            product=self.product_b,
            invoiced_quantity=Decimal("4"),
        )

        result = reconcile_order(self.order)

        self.assertEqual(result["fulfilment"], "shortfall")
        self.assertEqual(result["fully_supplied_count"], 1)
        self.assertEqual(result["part_supplied_count"], 1)

    def test_credit_reduces_net_supply(self):
        invoice = Invoice.objects.create(
            invoice_number="INV-002",
            order=self.order,
            processed_at=timezone.now(),
        )
        InvoiceLine.objects.create(
            invoice=invoice,
            product=self.product_a,
            invoiced_quantity=Decimal("10"),
            credited_quantity=Decimal("10"),
        )

        result = reconcile_order(self.order)
        first_line = next(
            line for line in result["line_results"] if line["code"] == "A"
        )

        self.assertEqual(first_line["supplied"], Decimal("0"))
        self.assertEqual(first_line["outcome"], "credited_back")


@override_settings(FLOWGEAR_API_KEY="test-secret")
class FlowgearApiTests(TestCase):
    def test_order_payload_is_idempotent(self):
        payload = {
            "request_id": "flowgear-run-001",
            "orders": [
                {
                    "figjam_id": "VPC_Z_ORD_419",
                    "synced_at": "2026-11-17T08:00:00+02:00",
                    "stage": "sales_order_raised",
                    "customer": {
                        "code": "NR-NYIKA",
                        "name": "N. Richards - Nyika [USD]",
                    },
                    "lines": [
                        {
                            "product_code": "1046",
                            "product_name": "Domestos Liquid Lemon",
                            "ordered_quantity": 20,
                        }
                    ],
                }
            ],
        }

        response = self.client.post(
            reverse("tracker:ingest_orders"),
            data=json.dumps(payload),
            content_type="application/json",
            headers={"X-Flowgear-Key": "test-secret"},
        )
        duplicate = self.client.post(
            reverse("tracker:ingest_orders"),
            data=json.dumps(payload),
            content_type="application/json",
            headers={"X-Flowgear-Key": "test-secret"},
        )

        self.assertEqual(response.status_code, 200)
        self.assertEqual(duplicate.status_code, 200)
        self.assertTrue(duplicate.json()["duplicate"])
        self.assertEqual(Order.objects.count(), 1)
