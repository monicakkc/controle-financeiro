import uuid
from decimal import Decimal

from django.conf import settings
from django.core.validators import MinValueValidator
from django.db import migrations, models
import django.db.models.deletion


class Migration(migrations.Migration):
    dependencies = [
        ("dashboard", "0012_financialgoal"),
        migrations.swappable_dependency(settings.AUTH_USER_MODEL),
    ]

    operations = [
        migrations.CreateModel(
            name="Debt",
            fields=[
                ("id", models.UUIDField(default=uuid.uuid4, editable=False, primary_key=True, serialize=False)),
                ("name", models.CharField(max_length=120)),
                ("creditor", models.CharField(max_length=120)),
                ("original_amount", models.DecimalField(blank=True, decimal_places=2, max_digits=14, null=True, validators=[MinValueValidator(Decimal("0.01"))])),
                ("current_balance", models.DecimalField(decimal_places=2, max_digits=14, validators=[MinValueValidator(Decimal("0"))])),
                ("monthly_payment", models.DecimalField(blank=True, decimal_places=2, max_digits=14, null=True, validators=[MinValueValidator(Decimal("0.01"))])),
                ("remaining_installments", models.PositiveSmallIntegerField(blank=True, null=True)),
                ("monthly_interest_rate", models.DecimalField(blank=True, decimal_places=4, max_digits=7, null=True, validators=[MinValueValidator(Decimal("0"))])),
                ("next_due_date", models.DateField(blank=True, null=True)),
                ("note", models.CharField(blank=True, max_length=500)),
                ("is_active", models.BooleanField(default=True)),
                ("created_at", models.DateTimeField(auto_now_add=True)),
                ("updated_at", models.DateTimeField(auto_now=True)),
                ("user", models.ForeignKey(on_delete=django.db.models.deletion.CASCADE, related_name="debts", to=settings.AUTH_USER_MODEL)),
            ],
            options={"ordering": ["is_active", "next_due_date", "name"]},
        ),
        migrations.AddConstraint(model_name="debt", constraint=models.UniqueConstraint(fields=("user", "name"), name="uq_debt_user_name")),
        migrations.AddConstraint(model_name="debt", constraint=models.CheckConstraint(condition=models.Q(("current_balance__gte", 0)), name="ck_debt_balance_nonnegative")),
        migrations.AddConstraint(model_name="debt", constraint=models.CheckConstraint(condition=models.Q(("original_amount__isnull", True), ("original_amount__gt", 0), _connector="OR"), name="ck_debt_original_positive")),
        migrations.AddConstraint(model_name="debt", constraint=models.CheckConstraint(condition=models.Q(("monthly_payment__isnull", True), ("monthly_payment__gt", 0), _connector="OR"), name="ck_debt_payment_positive")),
        migrations.AddConstraint(model_name="debt", constraint=models.CheckConstraint(condition=models.Q(("remaining_installments__isnull", True), ("remaining_installments__gt", 0), _connector="OR"), name="ck_debt_installments_positive")),
        migrations.AddConstraint(model_name="debt", constraint=models.CheckConstraint(condition=models.Q(("monthly_interest_rate__isnull", True), ("monthly_interest_rate__gte", 0), _connector="OR"), name="ck_debt_rate_nonnegative")),
        migrations.CreateModel(
            name="DebtAudit",
            fields=[
                ("id", models.UUIDField(default=uuid.uuid4, editable=False, primary_key=True, serialize=False)),
                ("action", models.CharField(choices=[("created", "Criada"), ("updated", "Alterada"), ("status_changed", "Situação alterada")], max_length=16)),
                ("before", models.JSONField(blank=True, null=True)),
                ("after", models.JSONField(blank=True, null=True)),
                ("created_at", models.DateTimeField(auto_now_add=True)),
                ("debt", models.ForeignKey(on_delete=django.db.models.deletion.CASCADE, related_name="audit_entries", to="dashboard.debt")),
                ("user", models.ForeignKey(on_delete=django.db.models.deletion.CASCADE, related_name="debt_audit_entries", to=settings.AUTH_USER_MODEL)),
            ],
            options={"ordering": ["-created_at"]},
        ),
        migrations.AddIndex(model_name="debtaudit", index=models.Index(fields=["debt", "created_at"], name="idx_debt_audit_debt_time")),
    ]
