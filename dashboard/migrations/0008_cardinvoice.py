import uuid
from decimal import Decimal

from django.conf import settings
from django.core.validators import MinValueValidator
from django.db import migrations, models
from django.db.models import F, Q
import django.db.models.deletion


class Migration(migrations.Migration):
    dependencies = [
        ("dashboard", "0007_cardtransactionaudit"),
        migrations.swappable_dependency(settings.AUTH_USER_MODEL),
    ]

    operations = [
        migrations.CreateModel(
            name="CardInvoice",
            fields=[
                ("id", models.UUIDField(default=uuid.uuid4, editable=False, primary_key=True, serialize=False)),
                ("period_start", models.DateField()),
                ("closing_date", models.DateField()),
                ("due_date", models.DateField()),
                ("amount", models.DecimalField(decimal_places=2, max_digits=14, validators=[MinValueValidator(Decimal("0.01"))])),
                ("revision", models.PositiveSmallIntegerField(default=1)),
                ("is_cancelled", models.BooleanField(default=False)),
                ("closed_at", models.DateTimeField(auto_now_add=True)),
                ("voided_at", models.DateTimeField(blank=True, null=True)),
                ("updated_at", models.DateTimeField(auto_now=True)),
                ("card", models.ForeignKey(on_delete=django.db.models.deletion.PROTECT, related_name="invoices", to="dashboard.paymentcard")),
                ("user", models.ForeignKey(on_delete=django.db.models.deletion.CASCADE, related_name="card_invoices", to=settings.AUTH_USER_MODEL)),
            ],
            options={"ordering": ["-due_date", "card__name"]},
        ),
        migrations.CreateModel(
            name="CardInvoiceLine",
            fields=[
                ("id", models.UUIDField(default=uuid.uuid4, editable=False, primary_key=True, serialize=False)),
                ("amount", models.DecimalField(decimal_places=2, max_digits=14, validators=[MinValueValidator(Decimal("0.01"))])),
                ("description_snapshot", models.CharField(max_length=240)),
                ("category_snapshot", models.CharField(max_length=100)),
                ("purchase_date_snapshot", models.DateField()),
                ("status_snapshot", models.CharField(default="confirmed", max_length=12)),
                ("invoice", models.ForeignKey(on_delete=django.db.models.deletion.CASCADE, related_name="lines", to="dashboard.cardinvoice")),
                ("transaction", models.ForeignKey(on_delete=django.db.models.deletion.PROTECT, related_name="invoice_lines", to="dashboard.cardtransaction")),
            ],
        ),
        migrations.CreateModel(
            name="CardInvoicePayment",
            fields=[
                ("id", models.UUIDField(default=uuid.uuid4, editable=False, primary_key=True, serialize=False)),
                ("amount", models.DecimalField(decimal_places=2, max_digits=14, validators=[MinValueValidator(Decimal("0.01"))])),
                ("paid_date", models.DateField()),
                ("is_cancelled", models.BooleanField(default=False)),
                ("created_at", models.DateTimeField(auto_now_add=True)),
                ("updated_at", models.DateTimeField(auto_now=True)),
                ("account", models.ForeignKey(on_delete=django.db.models.deletion.PROTECT, related_name="card_invoice_payments", to="dashboard.financialaccount")),
                ("invoice", models.OneToOneField(on_delete=django.db.models.deletion.PROTECT, related_name="payment", to="dashboard.cardinvoice")),
                ("user", models.ForeignKey(on_delete=django.db.models.deletion.CASCADE, related_name="card_invoice_payments", to=settings.AUTH_USER_MODEL)),
            ],
            options={"ordering": ["-paid_date"]},
        ),
        migrations.AddConstraint(
            model_name="cardinvoice",
            constraint=models.UniqueConstraint(fields=("user", "card", "closing_date", "revision"), name="uq_invoice_card_close_rev"),
        ),
        migrations.AddConstraint(
            model_name="cardinvoice",
            constraint=models.CheckConstraint(condition=Q(amount__gt=0), name="ck_invoice_amount_positive"),
        ),
        migrations.AddConstraint(
            model_name="cardinvoice",
            constraint=models.CheckConstraint(condition=Q(period_start__lte=F("closing_date")), name="ck_invoice_period_order"),
        ),
        migrations.AddConstraint(
            model_name="cardinvoiceline",
            constraint=models.CheckConstraint(condition=Q(amount__gt=0), name="ck_invoice_line_amount_positive"),
        ),
        migrations.AddConstraint(
            model_name="cardinvoiceline",
            constraint=models.UniqueConstraint(fields=("invoice", "transaction"), name="uq_invoice_line_transaction"),
        ),
        migrations.AddConstraint(
            model_name="cardinvoicepayment",
            constraint=models.CheckConstraint(condition=Q(amount__gt=0), name="ck_invoice_payment_amount_positive"),
        ),
        migrations.AddIndex(
            model_name="cardinvoice",
            index=models.Index(fields=["user", "due_date"], name="idx_invoice_user_due"),
        ),
    ]
