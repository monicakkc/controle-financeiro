import uuid
from decimal import Decimal

from django.conf import settings
from django.core.validators import MinValueValidator
from django.db import migrations, models
from django.db.models import Q
import django.db.models.deletion


class Migration(migrations.Migration):
    dependencies = [
        ("dashboard", "0004_monthlybudgetrecurrence"),
        migrations.swappable_dependency(settings.AUTH_USER_MODEL),
    ]

    operations = [
        migrations.CreateModel(
            name="PaymentCard",
            fields=[
                ("id", models.UUIDField(default=uuid.uuid4, editable=False, primary_key=True, serialize=False)),
                ("name", models.CharField(max_length=100)),
                ("card_type", models.CharField(choices=[("credit", "Crédito"), ("prepaid", "Pré-pago")], max_length=12)),
                ("credit_limit", models.DecimalField(blank=True, decimal_places=2, max_digits=14, null=True, validators=[MinValueValidator(Decimal("0.01"))])),
                ("closing_day", models.PositiveSmallIntegerField(blank=True, null=True)),
                ("due_day", models.PositiveSmallIntegerField(blank=True, null=True)),
                ("is_active", models.BooleanField(default=True)),
                ("created_at", models.DateTimeField(auto_now_add=True)),
                ("updated_at", models.DateTimeField(auto_now=True)),
                ("paying_account", models.ForeignKey(blank=True, null=True, on_delete=django.db.models.deletion.PROTECT, related_name="payment_cards", to="dashboard.financialaccount")),
                ("user", models.ForeignKey(on_delete=django.db.models.deletion.CASCADE, related_name="payment_cards", to=settings.AUTH_USER_MODEL)),
            ],
            options={"ordering": ["name"]},
        ),
        migrations.AddConstraint(
            model_name="paymentcard",
            constraint=models.UniqueConstraint(fields=("user", "name"), name="uq_card_user_name"),
        ),
        migrations.AddConstraint(
            model_name="paymentcard",
            constraint=models.CheckConstraint(condition=Q(credit_limit__isnull=True) | Q(credit_limit__gt=0), name="ck_card_limit_positive"),
        ),
        migrations.AddConstraint(
            model_name="paymentcard",
            constraint=models.CheckConstraint(condition=Q(closing_day__isnull=True) | Q(closing_day__gte=1, closing_day__lte=31), name="ck_card_closing_day"),
        ),
        migrations.AddConstraint(
            model_name="paymentcard",
            constraint=models.CheckConstraint(condition=Q(due_day__isnull=True) | Q(due_day__gte=1, due_day__lte=31), name="ck_card_due_day"),
        ),
        migrations.AddConstraint(
            model_name="paymentcard",
            constraint=models.CheckConstraint(
                condition=(
                    Q(card_type="credit", closing_day__isnull=False, due_day__isnull=False, paying_account__isnull=False)
                    | Q(card_type="prepaid", closing_day__isnull=True, due_day__isnull=True, paying_account__isnull=True, credit_limit__isnull=True)
                ),
                name="ck_card_type_configuration",
            ),
        ),
    ]
