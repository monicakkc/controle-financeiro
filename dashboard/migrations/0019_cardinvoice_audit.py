import uuid

from django.conf import settings
from django.db import migrations, models
import django.db.models.deletion


class Migration(migrations.Migration):
    dependencies = [
        ("dashboard", "0018_csvimportbatch_file_format"),
        migrations.swappable_dependency(settings.AUTH_USER_MODEL),
    ]

    operations = [
        migrations.CreateModel(
            name="CardInvoiceAudit",
            fields=[
                ("id", models.UUIDField(default=uuid.uuid4, editable=False, primary_key=True, serialize=False)),
                ("action", models.CharField(choices=[("closed", "Fechada"), ("voided", "Anulada")], max_length=12)),
                ("before", models.JSONField(blank=True, null=True)),
                ("after", models.JSONField(blank=True, null=True)),
                ("created_at", models.DateTimeField(auto_now_add=True)),
                ("invoice", models.ForeignKey(on_delete=django.db.models.deletion.CASCADE, related_name="audit_entries", to="dashboard.cardinvoice")),
                ("user", models.ForeignKey(on_delete=django.db.models.deletion.CASCADE, related_name="card_invoice_audit_entries", to=settings.AUTH_USER_MODEL)),
            ],
            options={"ordering": ["-created_at"]},
        ),
        migrations.AddIndex(
            model_name="cardinvoiceaudit",
            index=models.Index(fields=["invoice", "created_at"], name="idx_invoice_audit_created"),
        ),
        migrations.AddIndex(
            model_name="cardinvoiceaudit",
            index=models.Index(fields=["user", "created_at"], name="idx_invoice_audit_user_time"),
        ),
        migrations.CreateModel(
            name="CardInvoicePaymentAudit",
            fields=[
                ("id", models.UUIDField(default=uuid.uuid4, editable=False, primary_key=True, serialize=False)),
                ("action", models.CharField(choices=[("created", "Registrado"), ("updated", "Alterado"), ("cancelled", "Cancelado")], max_length=12)),
                ("before", models.JSONField(blank=True, null=True)),
                ("after", models.JSONField(blank=True, null=True)),
                ("created_at", models.DateTimeField(auto_now_add=True)),
                ("payment", models.ForeignKey(on_delete=django.db.models.deletion.CASCADE, related_name="audit_entries", to="dashboard.cardinvoicepayment")),
                ("user", models.ForeignKey(on_delete=django.db.models.deletion.CASCADE, related_name="card_invoice_payment_audit_entries", to=settings.AUTH_USER_MODEL)),
            ],
            options={"ordering": ["-created_at"]},
        ),
        migrations.AddIndex(
            model_name="cardinvoicepaymentaudit",
            index=models.Index(fields=["payment", "created_at"], name="idx_invoicepay_audit_created"),
        ),
        migrations.AddIndex(
            model_name="cardinvoicepaymentaudit",
            index=models.Index(fields=["user", "created_at"], name="idx_invoicepay_audit_user_time"),
        ),
    ]
