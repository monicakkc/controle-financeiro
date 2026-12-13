import uuid
from decimal import Decimal

from django.conf import settings
from django.core.validators import MinValueValidator
from django.db import migrations, models
from django.db.models import F, Q
import django.db.models.deletion


class Migration(migrations.Migration):
    dependencies = [
        ("dashboard", "0008_cardinvoice"),
        migrations.swappable_dependency(settings.AUTH_USER_MODEL),
    ]

    operations = [
        migrations.CreateModel(
            name="CardPurchase",
            fields=[
                ("id", models.UUIDField(default=uuid.uuid4, editable=False, primary_key=True, serialize=False)),
                ("description", models.CharField(max_length=240)),
                ("total_amount", models.DecimalField(decimal_places=2, max_digits=14, validators=[MinValueValidator(Decimal("0.01"))])),
                ("purchase_date", models.DateField()),
                ("installment_count", models.PositiveSmallIntegerField(default=1)),
                ("status", models.CharField(choices=[("planned", "Previsão"), ("confirmed", "Realizada"), ("cancelled", "Cancelada")], max_length=12)),
                ("created_at", models.DateTimeField(auto_now_add=True)),
                ("updated_at", models.DateTimeField(auto_now=True)),
                ("card", models.ForeignKey(on_delete=django.db.models.deletion.PROTECT, related_name="purchases", to="dashboard.paymentcard")),
                ("category", models.ForeignKey(on_delete=django.db.models.deletion.PROTECT, related_name="card_purchases", to="dashboard.category")),
                ("user", models.ForeignKey(on_delete=django.db.models.deletion.CASCADE, related_name="card_purchases", to=settings.AUTH_USER_MODEL)),
            ],
            options={"ordering": ["-purchase_date", "description"]},
        ),
        migrations.CreateModel(
            name="CardPurchaseAudit",
            fields=[
                ("id", models.UUIDField(default=uuid.uuid4, editable=False, primary_key=True, serialize=False)),
                ("action", models.CharField(choices=[("created", "Criada"), ("updated", "Alterada"), ("cancelled", "Cancelada")], max_length=12)),
                ("before", models.JSONField(blank=True, null=True)),
                ("after", models.JSONField(blank=True, null=True)),
                ("created_at", models.DateTimeField(auto_now_add=True)),
                ("purchase", models.ForeignKey(on_delete=django.db.models.deletion.CASCADE, related_name="audit_entries", to="dashboard.cardpurchase")),
                ("user", models.ForeignKey(on_delete=django.db.models.deletion.CASCADE, related_name="card_purchase_audit_entries", to=settings.AUTH_USER_MODEL)),
            ],
            options={"ordering": ["-created_at"]},
        ),
        migrations.AddField(
            model_name="cardtransaction",
            name="purchase_plan",
            field=models.ForeignKey(blank=True, null=True, on_delete=django.db.models.deletion.PROTECT, related_name="installments", to="dashboard.cardpurchase"),
        ),
        migrations.AddField(
            model_name="cardtransaction",
            name="installment_number",
            field=models.PositiveSmallIntegerField(default=1),
        ),
        migrations.AddField(
            model_name="cardtransaction",
            name="installment_count",
            field=models.PositiveSmallIntegerField(default=1),
        ),
        migrations.AddConstraint(
            model_name="cardpurchase",
            constraint=models.CheckConstraint(condition=Q(total_amount__gt=0), name="ck_cardpurchase_amount_positive"),
        ),
        migrations.AddConstraint(
            model_name="cardpurchase",
            constraint=models.CheckConstraint(condition=Q(installment_count__gte=1, installment_count__lte=48), name="ck_cardpurchase_installments_range"),
        ),
        migrations.AddConstraint(
            model_name="cardtransaction",
            constraint=models.CheckConstraint(condition=Q(installment_number__gte=1) & Q(installment_number__lte=F("installment_count")), name="ck_cardtx_installment_order"),
        ),
        migrations.AddConstraint(
            model_name="cardtransaction",
            constraint=models.CheckConstraint(condition=Q(installment_count__gte=1, installment_count__lte=48), name="ck_cardtx_installment_count"),
        ),
        migrations.AddIndex(
            model_name="cardpurchaseaudit",
            index=models.Index(fields=["purchase", "created_at"], name="idx_cardpurchase_audit_created"),
        ),
        migrations.AddIndex(
            model_name="cardpurchaseaudit",
            index=models.Index(fields=["user", "created_at"], name="idx_cardpur_audit_user_time"),
        ),
    ]
