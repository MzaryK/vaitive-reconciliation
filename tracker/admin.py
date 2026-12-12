from django.contrib import admin

from .models import (
    Customer,
    IntegrationLog,
    Invoice,
    InvoiceLine,
    Order,
    OrderLine,
    Product,
)


class OrderLineInline(admin.TabularInline):
    model = OrderLine
    extra = 0


class InvoiceInline(admin.TabularInline):
    model = Invoice
    extra = 0


@admin.register(Order)
class OrderAdmin(admin.ModelAdmin):
    list_display = ("figjam_id", "customer", "synced_at", "stage")
    list_filter = ("stage", "synced_at")
    search_fields = ("figjam_id", "customer__name", "customer__account_code")
    inlines = (OrderLineInline, InvoiceInline)


class InvoiceLineInline(admin.TabularInline):
    model = InvoiceLine
    extra = 0


@admin.register(Invoice)
class InvoiceAdmin(admin.ModelAdmin):
    list_display = ("invoice_number", "order", "processed_at")
    search_fields = ("invoice_number", "order__figjam_id")
    inlines = (InvoiceLineInline,)


@admin.register(Customer)
class CustomerAdmin(admin.ModelAdmin):
    list_display = ("account_code", "name")
    search_fields = ("account_code", "name")


@admin.register(Product)
class ProductAdmin(admin.ModelAdmin):
    list_display = ("code", "name")
    search_fields = ("code", "name")


@admin.register(IntegrationLog)
class IntegrationLogAdmin(admin.ModelAdmin):
    list_display = (
        "request_id",
        "entity_type",
        "status",
        "records_received",
        "received_at",
    )
    list_filter = ("entity_type", "status", "received_at")
    search_fields = ("request_id", "error_message")
