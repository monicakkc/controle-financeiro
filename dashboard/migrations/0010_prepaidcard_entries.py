import uuid
from decimal import Decimal

from django.conf import settings
from django.core.validators import MinValueValidator
from django.db import migrations, models
import django.db.models.deletion


class Migration(migrations.Migration):
    dependencies = [
        ("dashboard", "0009_cardpurchase_installments"),
        migrations.swappable_dependency(settings.AUTH_USER_MODEL),
    ]

    operations = [
        migrations.CreateModel(
            name="PrepaidCardEntry",
            fields=[
                ("id", models.UUIDField(default=uuid.uuid4, editable=False, primary_key=True, serialize=False)),
                ("entry_type", models.CharField(choices=[("opening", "Saldo inicial"), ("load", "Crédito / recarga"), ("purchase", "Compra")], max_length=12)),
                ("description", models.CharField(max_length=240)),
                ("amount", models.DecimalField(decimal_places=2, max_digits=14, validators=[MinValueValidator(Decimal("0.01"))])),
                ("event_date", models.DateField()),
                ("status", models.CharField(choices=[("planned", "Previsão"), ("confirmed", "Realizada"), ("cancelled", "Cancelada")], max_length=12)),
                ("created_at", models.DateTimeField(auto_now_add=True)),
                ("updated_at", models.DateTimeField(auto_now=True)),
                ("account", models.ForeignKey(blank=True, null=True, on_delete=django.db.models.deletion.PROTECT, related_name="prepaid_card_loads", to="dashboard.financialaccount")),
                ("card", models.ForeignKey(on_delete=django.db.models.deletion.PROTECT, related_name="prepaid_entries", to="dashboard.paymentcard")),
                ("category", models.ForeignKey(blank=True, null=True, on_delete=django.db.models.deletion.PROTECT, related_name="prepaid_card_purchases", to="dashboard.category")),
                ("user", models.ForeignKey(on_delete=django.db.models.deletion.CASCADE, related_name="prepaid_card_entries", to=settings.AUTH_USER_MODEL)),
            ],
            options={"ordering": ["-event_date", "description"]},
        ),
        migrations.CreateModel(
            name="PrepaidCardEntryAudit",
            fields=[
                ("id", models.UUIDField(default=uuid.uuid4, editable=False, primary_key=True, serialize=False)),
                ("action", models.CharField(choices=[("created", "Criada"), ("updated", "Alterada"), ("cancelled", "Cancelada")], max_length=12)),
                ("before", models.JSONField(blank=True, null=True)),
                ("after", models.JSONField(blank=True, null=True)),
                ("created_at", models.DateTimeField(auto_now_add=True)),
                ("entry", models.ForeignKey(on_delete=django.db.models.deletion.CASCADE, related_name="audit_entries", to="dashboard.prepaidcardentry")),
                ("user", models.ForeignKey(on_delete=django.db.models.deletion.CASCADE, related_name="prepaid_entry_audit_entries", to=settings.AUTH_USER_MODEL)),
            ],
            options={"ordering": ["-created_at"]},
        ),
        migrations.AddConstraint(
            model_name="prepaidcardentry",
            constraint=models.CheckConstraint(condition=models.Q(amount__gt=0), name="ck_prepaid_entry_amount_positive"),
        ),
        migrations.AddIndex(
            model_name="prepaidcardentry",
            index=models.Index(fields=["user", "event_date", "status"], name="idx_prepaid_user_date_state"),
        ),
        migrations.AddIndex(
            model_name="prepaidcardentry",
            index=models.Index(fields=["user", "card", "event_date"], name="idx_prepaid_user_card_date"),
        ),
        migrations.AddIndex(
            model_name="prepaidcardentryaudit",
            index=models.Index(fields=["entry", "created_at"], name="idx_prepaid_audit_entry_time"),
        ),
        migrations.AddIndex(
            model_name="prepaidcardentryaudit",
            index=models.Index(fields=["user", "created_at"], name="idx_prepaid_audit_user_time"),
        ),
    ]
