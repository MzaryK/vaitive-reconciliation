from decimal import Decimal

from django.db import models


class Customer(models.Model):
    account_code = models.CharField(max_length=80, unique=True)
    name = models.CharField(max_length=255)
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        ordering = ["name"]

    def __str__(self):
        return f"{self.account_code} - {self.name}"


class Product(models.Model):
    code = models.CharField(max_length=80, unique=True)
    name = models.CharField(max_length=255)
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        ordering = ["name"]

    def __str__(self):
        return f"{self.code} - {self.name}"


class Order(models.Model):
    class Stage(models.TextChoices):
        NOT_STARTED = "not_started", "Not started"
        QUOTED = "quoted", "Quoted"
        SALES_ORDER_RAISED = "sales_order_raised", "Sales order raised"
        INVOICED = "invoiced", "Invoiced"
        CANCELLED = "cancelled", "Cancelled"

    figjam_id = models.CharField(max_length=120, unique=True, db_index=True)
    customer = models.ForeignKey(
        Customer,
        on_delete=models.PROTECT,
        related_name="orders",
    )
    synced_at = models.DateTimeField(db_index=True)
    stage = models.CharField(
        max_length=30,
        choices=Stage.choices,
        default=Stage.NOT_STARTED,
        db_index=True,
    )
    raw_payload = models.JSONField(default=dict, blank=True)
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        ordering = ["-synced_at", "-id"]

    def __str__(self):
        return self.figjam_id


class OrderLine(models.Model):
    order = models.ForeignKey(
        Order,
        on_delete=models.CASCADE,
        related_name="lines",
    )
    product = models.ForeignKey(
        Product,
        on_delete=models.PROTECT,
        related_name="order_lines",
    )
    ordered_quantity = models.DecimalField(
        max_digits=14,
        decimal_places=3,
    )
    unit_price = models.DecimalField(
        max_digits=14,
        decimal_places=2,
        default=Decimal("0.00"),
    )

    class Meta:
        ordering = ["product__name"]
        constraints = [
            models.UniqueConstraint(
                fields=["order", "product"],
                name="unique_product_per_order",
            )
        ]

    def __str__(self):
        return f"{self.order.figjam_id} - {self.product.code}"


class Invoice(models.Model):
    invoice_number = models.CharField(max_length=120, unique=True, db_index=True)
    order = models.ForeignKey(
        Order,
        on_delete=models.CASCADE,
        related_name="invoices",
    )
    processed_at = models.DateTimeField(db_index=True)
    raw_payload = models.JSONField(default=dict, blank=True)
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        ordering = ["processed_at", "invoice_number"]

    def __str__(self):
        return self.invoice_number


class InvoiceLine(models.Model):
    invoice = models.ForeignKey(
        Invoice,
        on_delete=models.CASCADE,
        related_name="lines",
    )
    product = models.ForeignKey(
        Product,
        on_delete=models.PROTECT,
        related_name="invoice_lines",
    )
    invoiced_quantity = models.DecimalField(
        max_digits=14,
        decimal_places=3,
        default=Decimal("0.000"),
    )
    credited_quantity = models.DecimalField(
        max_digits=14,
        decimal_places=3,
        default=Decimal("0.000"),
    )

    class Meta:
        constraints = [
            models.UniqueConstraint(
                fields=["invoice", "product"],
                name="unique_product_per_invoice",
            )
        ]

    @property
    def net_supplied_quantity(self):
        return max(
            self.invoiced_quantity - self.credited_quantity,
            Decimal("0"),
        )

    def __str__(self):
        return f"{self.invoice.invoice_number} - {self.product.code}"


class IntegrationLog(models.Model):
    class Status(models.TextChoices):
        RECEIVED = "received", "Received"
        PROCESSED = "processed", "Processed"
        FAILED = "failed", "Failed"

    request_id = models.CharField(max_length=160, unique=True)
    entity_type = models.CharField(max_length=40)
    status = models.CharField(
        max_length=20,
        choices=Status.choices,
        default=Status.RECEIVED,
    )
    records_received = models.PositiveIntegerField(default=0)
    error_message = models.TextField(blank=True)
    received_at = models.DateTimeField(auto_now_add=True)
    processed_at = models.DateTimeField(null=True, blank=True)

    class Meta:
        ordering = ["-received_at"]

    def __str__(self):
        return f"{self.request_id} ({self.status})"
