import uuid
from decimal import Decimal

from django.conf import settings
from django.core.validators import MinValueValidator
from django.db import migrations, models
from django.db.models import Q
import django.db.models.deletion


class Migration(migrations.Migration):
    dependencies = [
        ("dashboard", "0002_financialmovementaudit"),
        migrations.swappable_dependency(settings.AUTH_USER_MODEL),
    ]

    operations = [
        migrations.CreateModel(
            name="MonthlyBudget",
            fields=[
                ("id", models.UUIDField(default=uuid.uuid4, editable=False, primary_key=True, serialize=False)),
                ("year", models.PositiveSmallIntegerField()),
                ("month", models.PositiveSmallIntegerField()),
                ("amount", models.DecimalField(decimal_places=2, max_digits=14, validators=[MinValueValidator(Decimal("0.01"))])),
                ("note", models.CharField(blank=True, max_length=240)),
                ("created_at", models.DateTimeField(auto_now_add=True)),
                ("updated_at", models.DateTimeField(auto_now=True)),
                ("category", models.ForeignKey(on_delete=django.db.models.deletion.PROTECT, related_name="monthly_budgets", to="dashboard.category")),
                ("user", models.ForeignKey(on_delete=django.db.models.deletion.CASCADE, related_name="monthly_budgets", to=settings.AUTH_USER_MODEL)),
            ],
            options={"ordering": ["category__kind", "category__name"]},
        ),
        migrations.AddConstraint(
            model_name="monthlybudget",
            constraint=models.UniqueConstraint(fields=("user", "category", "year", "month"), name="uq_budget_user_category_month"),
        ),
        migrations.AddConstraint(
            model_name="monthlybudget",
            constraint=models.CheckConstraint(condition=Q(month__gte=1, month__lte=12), name="ck_budget_month_range"),
        ),
        migrations.AddConstraint(
            model_name="monthlybudget",
            constraint=models.CheckConstraint(condition=Q(amount__gt=0), name="ck_budget_amount_positive"),
        ),
    ]
