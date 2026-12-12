# Vaitive Order Reconciliation

A separate Django application for reconciling FIGJAM orders against Sage invoices received through Flowgear.

## What the first version covers

- Orders received during a reporting period
- Orders with at least one Sage invoice
- Calendar-day lead time from FIGJAM/Sage sync to first invoice
- Product lines supplied in full
- Product lines not supplied at all
- Part-supplied and credited-back lines in the order drill-down
- Orders still awaiting invoices, including current stage and waiting days
- Product drill-down: ordered, invoiced, credited and net supplied quantities
- Idempotent Flowgear API ingestion using `request_id`
- Staff-only dashboard and Django admin

## Local setup

```powershell
cd vaitive_reconciliation
py -m venv venv
venv\Scripts\Activate.ps1
pip install -r requirements.txt
Copy-Item .env.example .env
python manage.py makemigrations
python manage.py migrate
python manage.py createsuperuser
python manage.py runserver
```

Open `http://127.0.0.1:8000/dashboard/` and sign in with the staff account.

## Flowgear authentication

Set a strong `FLOWGEAR_API_KEY` in `.env`. Flowgear must send it in every request:

```http
X-Flowgear-Key: your-secret-key
Content-Type: application/json
```

Do not put this key in a query string.

## Orders endpoint

`POST /api/v1/flowgear/orders/`

```json
{
  "request_id": "orders-2026-11-17T10:00:00Z",
  "orders": [
    {
      "figjam_id": "VPC_Z_ORD_419",
      "synced_at": "2026-11-17T08:00:00+02:00",
      "stage": "sales_order_raised",
      "customer": {
        "code": "NR-NYIKA",
        "name": "N. RICHARDS - NYIKA [USD]"
      },
      "lines": [
        {
          "product_code": "1046",
          "product_name": "Domestos Liquid Lemon (20x750ml)",
          "ordered_quantity": 20,
          "unit_price": 12.50
        }
      ]
    }
  ]
}
```

Valid `stage` values are:

- `not_started`
- `quoted`
- `sales_order_raised`
- `invoiced`
- `cancelled`

## Invoices endpoint

`POST /api/v1/flowgear/invoices/`

```json
{
  "request_id": "invoices-2026-11-17T10:05:00Z",
  "invoices": [
    {
      "invoice_number": "INV228837",
      "figjam_id": "VPC_Z_ORD_419",
      "processed_at": "2026-11-17T09:30:00+02:00",
      "lines": [
        {
          "product_code": "1046",
          "product_name": "Domestos Liquid Lemon (20x750ml)",
          "invoiced_quantity": 20,
          "credited_quantity": 0
        }
      ]
    }
  ]
}
```

Flowgear should send orders before invoices. Reusing a completed `request_id` returns a successful duplicate response without creating duplicate data.

## Matching rules

- `figjam_id` is the common order reference between FIGJAM, Flowgear and Sage.
- `invoice_number` uniquely identifies a Sage invoice.
- `product_code` joins order lines to invoice lines.
- Net supplied quantity equals invoiced quantity minus credited quantity.
- The first invoice date is used to calculate lead time.

Before connecting production, confirm that these three references are present and stable in the actual Sage queries.

## Production placement

The intended server layout is separate from FIGJAM Wrapped:

```text
/var/www/vaitive_reconciliation/
/etc/vaitive-reconciliation.env
/run/vaitive_reconciliation/gunicorn.sock
```

Use a separate PostgreSQL database, systemd service, Nginx server block and domain such as `orders.finpal.co.zw`.
