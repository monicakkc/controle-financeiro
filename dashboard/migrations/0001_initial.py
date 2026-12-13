import uuid
from decimal import Decimal

from django.conf import settings
from django.core.validators import MinValueValidator
from django.db import migrations, models
from django.db.models import F, Q
import django.db.models.deletion


class Migration(migrations.Migration):
    initial = True

    dependencies = [migrations.swappable_dependency(settings.AUTH_USER_MODEL)]

    operations = [
        migrations.CreateModel(
            name="FinancialAccount",
            fields=[
                ("id", models.UUIDField(default=uuid.uuid4, editable=False, primary_key=True, serialize=False)),
                ("name", models.CharField(max_length=100)),
                ("account_type", models.CharField(choices=[("bank", "Conta bancária"), ("cash", "Dinheiro"), ("prepaid", "Cartão pré-pago")], max_length=16)),
                ("opening_balance", models.DecimalField(decimal_places=2, default=0, max_digits=14)),
                ("opening_date", models.DateField()),
                ("currency", models.CharField(default="BRL", max_length=3)),
                ("is_active", models.BooleanField(default=True)),
                ("created_at", models.DateTimeField(auto_now_add=True)),
                ("updated_at", models.DateTimeField(auto_now=True)),
                ("user", models.ForeignKey(on_delete=django.db.models.deletion.CASCADE, related_name="financial_accounts", to=settings.AUTH_USER_MODEL)),
            ],
            options={"ordering": ["name"]},
        ),
        migrations.CreateModel(
            name="Category",
            fields=[
                ("id", models.UUIDField(default=uuid.uuid4, editable=False, primary_key=True, serialize=False)),
                ("name", models.CharField(max_length=100)),
                ("kind", models.CharField(choices=[("income", "Receita"), ("expense", "Despesa")], max_length=12)),
                ("is_active", models.BooleanField(default=True)),
                ("created_at", models.DateTimeField(auto_now_add=True)),
                ("parent", models.ForeignKey(blank=True, null=True, on_delete=django.db.models.deletion.PROTECT, related_name="children", to="dashboard.category")),
                ("user", models.ForeignKey(on_delete=django.db.models.deletion.CASCADE, related_name="financial_categories", to=settings.AUTH_USER_MODEL)),
            ],
            options={"ordering": ["kind", "name"]},
        ),
        migrations.CreateModel(
            name="FinancialMovement",
            fields=[
                ("id", models.UUIDField(default=uuid.uuid4, editable=False, primary_key=True, serialize=False)),
                ("description", models.CharField(max_length=240)),
                ("normalized_description", models.CharField(blank=True, max_length=240)),
                ("original_description", models.CharField(blank=True, max_length=240)),
                ("amount", models.DecimalField(decimal_places=2, max_digits=14, validators=[MinValueValidator(Decimal("0.01"))])),
                ("currency", models.CharField(default="BRL", max_length=3)),
                ("movement_type", models.CharField(choices=[("income", "Receita"), ("expense", "Despesa"), ("transfer", "Transferência própria"), ("adjustment", "Ajuste de saldo"), ("refund", "Estorno ou reembolso")], max_length=16)),
                ("status", models.CharField(choices=[("planned", "Previsto"), ("pending", "Pendente"), ("confirmed", "Confirmado"), ("reconciled", "Conciliado"), ("cancelled", "Cancelado")], default="confirmed", max_length=16)),
                ("source", models.CharField(choices=[("manual", "Manual"), ("conversation", "Conversa"), ("import", "Importação")], default="manual", max_length=16)),
                ("competence_date", models.DateField()),
                ("due_date", models.DateField(blank=True, null=True)),
                ("settlement_date", models.DateField(blank=True, null=True)),
                ("external_source", models.CharField(blank=True, max_length=80, null=True)),
                ("external_reference", models.CharField(blank=True, max_length=180, null=True)),
                ("created_at", models.DateTimeField(auto_now_add=True)),
                ("updated_at", models.DateTimeField(auto_now=True)),
                ("account", models.ForeignKey(blank=True, null=True, on_delete=django.db.models.deletion.PROTECT, related_name="movements", to="dashboard.financialaccount")),
                ("category", models.ForeignKey(blank=True, null=True, on_delete=django.db.models.deletion.PROTECT, related_name="movements", to="dashboard.category")),
                ("destination_account", models.ForeignKey(blank=True, null=True, on_delete=django.db.models.deletion.PROTECT, related_name="incoming_transfers", to="dashboard.financialaccount")),
                ("original_movement", models.ForeignKey(blank=True, null=True, on_delete=django.db.models.deletion.PROTECT, related_name="refunds", to="dashboard.financialmovement")),
                ("user", models.ForeignKey(on_delete=django.db.models.deletion.CASCADE, related_name="financial_movements", to=settings.AUTH_USER_MODEL)),
            ],
            options={"ordering": ["-competence_date", "-created_at"]},
        ),
        migrations.AddConstraint(
            model_name="financialaccount",
            constraint=models.UniqueConstraint(fields=("user", "name"), name="uq_account_user_name"),
        ),
        migrations.AddConstraint(
            model_name="category",
            constraint=models.UniqueConstraint(fields=("user", "kind", "name"), name="uq_category_user_kind_name"),
        ),
        migrations.AddIndex(
            model_name="financialmovement",
            index=models.Index(fields=["user", "competence_date"], name="idx_move_user_comp"),
        ),
        migrations.AddIndex(
            model_name="financialmovement",
            index=models.Index(fields=["user", "status", "competence_date"], name="idx_move_user_state"),
        ),
        migrations.AddIndex(
            model_name="financialmovement",
            index=models.Index(fields=["user", "settlement_date"], name="idx_move_user_settle"),
        ),
        migrations.AddConstraint(
            model_name="financialmovement",
            constraint=models.CheckConstraint(condition=Q(amount__gt=0), name="ck_movement_positive_amount"),
        ),
        migrations.AddConstraint(
            model_name="financialmovement",
            constraint=models.CheckConstraint(
                condition=(
                    (Q(movement_type="transfer", account__isnull=False, destination_account__isnull=False) & ~Q(account=F("destination_account")))
                    | (~Q(movement_type="transfer") & Q(destination_account__isnull=True))
                ),
                name="ck_movement_transfer_accounts",
            ),
        ),
        migrations.AddConstraint(
            model_name="financialmovement",
            constraint=models.UniqueConstraint(fields=("user", "external_source", "external_reference"), name="uq_movement_external_ref"),
        ),
    ]
