import uuid
from decimal import Decimal

from django.conf import settings
from django.core.validators import MinValueValidator
from django.db import migrations, models
from django.db.models import Q
import django.db.models.deletion


class Migration(migrations.Migration):
    dependencies = [
        ("dashboard", "0003_monthlybudget"),
        migrations.swappable_dependency(settings.AUTH_USER_MODEL),
    ]

    operations = [
        migrations.CreateModel(
            name="MonthlyBudgetRecurrence",
            fields=[
                ("id", models.UUIDField(default=uuid.uuid4, editable=False, primary_key=True, serialize=False)),
                ("amount", models.DecimalField(decimal_places=2, max_digits=14, validators=[MinValueValidator(Decimal("0.01"))])),
                ("start_year", models.PositiveSmallIntegerField()),
                ("start_month", models.PositiveSmallIntegerField()),
                ("end_year", models.PositiveSmallIntegerField(blank=True, null=True)),
                ("end_month", models.PositiveSmallIntegerField(blank=True, null=True)),
                ("note", models.CharField(blank=True, max_length=240)),
                ("created_at", models.DateTimeField(auto_now_add=True)),
                ("category", models.ForeignKey(on_delete=django.db.models.deletion.PROTECT, related_name="budget_recurrences", to="dashboard.category")),
                ("user", models.ForeignKey(on_delete=django.db.models.deletion.CASCADE, related_name="budget_recurrences", to=settings.AUTH_USER_MODEL)),
            ],
            options={"ordering": ["category__kind", "category__name", "start_year", "start_month"]},
        ),
        migrations.AddConstraint(
            model_name="monthlybudgetrecurrence",
            constraint=models.UniqueConstraint(fields=("user", "category", "start_year", "start_month"), name="uq_budget_recurrence_start"),
        ),
        migrations.AddConstraint(
            model_name="monthlybudgetrecurrence",
            constraint=models.CheckConstraint(condition=Q(start_month__gte=1, start_month__lte=12), name="ck_recurrence_start_month"),
        ),
        migrations.AddConstraint(
            model_name="monthlybudgetrecurrence",
            constraint=models.CheckConstraint(condition=Q(end_month__isnull=True) | Q(end_month__gte=1, end_month__lte=12), name="ck_recurrence_end_month"),
        ),
        migrations.AddConstraint(
            model_name="monthlybudgetrecurrence",
            constraint=models.CheckConstraint(condition=Q(amount__gt=0), name="ck_recurrence_amount_positive"),
        ),
    ]
