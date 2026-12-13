import uuid
from decimal import Decimal

from django.conf import settings
from django.core.validators import MinValueValidator
from django.db import migrations, models
import django.db.models.deletion


class Migration(migrations.Migration):
    dependencies = [
        ("dashboard", "0013_debt"),
        migrations.swappable_dependency(settings.AUTH_USER_MODEL),
    ]

    operations = [
        migrations.CreateModel(
            name="DebtPayment",
            fields=[
                ("id", models.UUIDField(default=uuid.uuid4, editable=False, primary_key=True, serialize=False)),
                ("date", models.DateField()),
                ("amount", models.DecimalField(decimal_places=2, max_digits=14, validators=[MinValueValidator(Decimal("0.01"))])),
                ("status", models.CharField(choices=[("planned", "Planejada"), ("confirmed", "Realizada"), ("cancelled", "Cancelada")], default="planned", max_length=12)),
                ("note", models.CharField(blank=True, max_length=240)),
                ("created_at", models.DateTimeField(auto_now_add=True)),
                ("updated_at", models.DateTimeField(auto_now=True)),
                ("account", models.ForeignKey(on_delete=django.db.models.deletion.PROTECT, related_name="debt_payments", to="dashboard.financialaccount")),
                ("category", models.ForeignKey(blank=True, null=True, on_delete=django.db.models.deletion.PROTECT, related_name="debt_payments", to="dashboard.category")),
                ("debt", models.ForeignKey(on_delete=django.db.models.deletion.PROTECT, related_name="payments", to="dashboard.debt")),
                ("movement", models.OneToOneField(blank=True, null=True, on_delete=django.db.models.deletion.PROTECT, related_name="debt_payment", to="dashboard.financialmovement")),
                ("user", models.ForeignKey(on_delete=django.db.models.deletion.CASCADE, related_name="debt_payments", to=settings.AUTH_USER_MODEL)),
            ],
            options={"ordering": ["-date", "-created_at"]},
        ),
        migrations.AddConstraint(model_name="debtpayment", constraint=models.CheckConstraint(condition=models.Q(("amount__gt", 0)), name="ck_debtpay_amount_positive")),
        migrations.AddIndex(model_name="debtpayment", index=models.Index(fields=["user", "date"], name="idx_debt_payment_user_date")),
        migrations.CreateModel(
            name="DebtPaymentAudit",
            fields=[
                ("id", models.UUIDField(default=uuid.uuid4, editable=False, primary_key=True, serialize=False)),
                ("action", models.CharField(choices=[("created", "Criado"), ("updated", "Alterado"), ("cancelled", "Cancelado")], max_length=12)),
                ("before", models.JSONField(blank=True, null=True)),
                ("after", models.JSONField(blank=True, null=True)),
                ("created_at", models.DateTimeField(auto_now_add=True)),
                ("payment", models.ForeignKey(on_delete=django.db.models.deletion.CASCADE, related_name="audit_entries", to="dashboard.debtpayment")),
                ("user", models.ForeignKey(on_delete=django.db.models.deletion.CASCADE, related_name="debt_payment_audit_entries", to=settings.AUTH_USER_MODEL)),
            ],
            options={"ordering": ["-created_at"]},
        ),
        migrations.AddIndex(model_name="debtpaymentaudit", index=models.Index(fields=["payment", "created_at"], name="idx_debtpay_audit_pay_time")),
    ]
