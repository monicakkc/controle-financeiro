import uuid

from django.conf import settings
from django.db import migrations, models
import django.db.models.deletion
import django.core.validators
from decimal import Decimal


class Migration(migrations.Migration):
    dependencies = [
        ("dashboard", "0011_csvimportbatch"),
        migrations.swappable_dependency(settings.AUTH_USER_MODEL),
    ]

    operations = [
        migrations.CreateModel(
            name="FinancialGoal",
            fields=[
                ("id", models.UUIDField(default=uuid.uuid4, editable=False, primary_key=True, serialize=False)),
                ("name", models.CharField(max_length=120)),
                ("target_amount", models.DecimalField(decimal_places=2, max_digits=14, validators=[django.core.validators.MinValueValidator(Decimal("0.01"))])),
                ("initial_saved", models.DecimalField(decimal_places=2, default=0, max_digits=14, validators=[django.core.validators.MinValueValidator(Decimal("0"))])),
                ("target_date", models.DateField(blank=True, null=True)),
                ("note", models.CharField(blank=True, max_length=240)),
                ("is_active", models.BooleanField(default=True)),
                ("created_at", models.DateTimeField(auto_now_add=True)),
                ("updated_at", models.DateTimeField(auto_now=True)),
                ("user", models.ForeignKey(on_delete=django.db.models.deletion.CASCADE, related_name="financial_goals", to=settings.AUTH_USER_MODEL)),
                ("reserve_account", models.ForeignKey(on_delete=django.db.models.deletion.PROTECT, related_name="financial_goals", to="dashboard.financialaccount")),
            ],
            options={"ordering": ["is_active", "target_date", "name"]},
        ),
        migrations.AddConstraint(model_name="financialgoal", constraint=models.UniqueConstraint(fields=("user", "name"), name="uq_goal_user_name")),
        migrations.AddConstraint(model_name="financialgoal", constraint=models.CheckConstraint(condition=models.Q(("target_amount__gt", 0)), name="ck_goal_target_positive")),
        migrations.AddConstraint(model_name="financialgoal", constraint=models.CheckConstraint(condition=models.Q(("initial_saved__gte", 0)), name="ck_goal_initial_nonnegative")),
        migrations.CreateModel(
            name="GoalContribution",
            fields=[
                ("id", models.UUIDField(default=uuid.uuid4, editable=False, primary_key=True, serialize=False)),
                ("date", models.DateField()),
                ("direction", models.CharField(choices=[("deposit", "Aporte"), ("withdrawal", "Retirada")], default="deposit", max_length=12)),
                ("amount", models.DecimalField(decimal_places=2, max_digits=14, validators=[django.core.validators.MinValueValidator(Decimal("0.01"))])),
                ("status", models.CharField(choices=[("planned", "Planejada"), ("confirmed", "Realizada"), ("cancelled", "Cancelada")], default="planned", max_length=12)),
                ("note", models.CharField(blank=True, max_length=240)),
                ("created_at", models.DateTimeField(auto_now_add=True)),
                ("updated_at", models.DateTimeField(auto_now=True)),
                ("goal", models.ForeignKey(on_delete=django.db.models.deletion.PROTECT, related_name="contributions", to="dashboard.financialgoal")),
                ("source_account", models.ForeignKey(on_delete=django.db.models.deletion.PROTECT, related_name="goal_contributions_out", to="dashboard.financialaccount")),
                ("movement", models.OneToOneField(blank=True, null=True, on_delete=django.db.models.deletion.PROTECT, related_name="goal_contribution", to="dashboard.financialmovement")),
                ("user", models.ForeignKey(on_delete=django.db.models.deletion.CASCADE, related_name="goal_contributions", to=settings.AUTH_USER_MODEL)),
            ],
            options={"ordering": ["-date", "-created_at"]},
        ),
        migrations.AddConstraint(model_name="goalcontribution", constraint=models.CheckConstraint(condition=models.Q(("amount__gt", 0)), name="ck_goal_contrib_positive")),
        migrations.AddIndex(model_name="goalcontribution", index=models.Index(fields=["user", "date"], name="idx_goal_contrib_user_date")),
        migrations.CreateModel(
            name="GoalContributionAudit",
            fields=[
                ("id", models.UUIDField(default=uuid.uuid4, editable=False, primary_key=True, serialize=False)),
                ("action", models.CharField(choices=[("created", "Criado"), ("updated", "Alterado"), ("cancelled", "Cancelado")], max_length=12)),
                ("before", models.JSONField(blank=True, null=True)),
                ("after", models.JSONField(blank=True, null=True)),
                ("created_at", models.DateTimeField(auto_now_add=True)),
                ("contribution", models.ForeignKey(on_delete=django.db.models.deletion.CASCADE, related_name="audit_entries", to="dashboard.goalcontribution")),
                ("user", models.ForeignKey(on_delete=django.db.models.deletion.CASCADE, related_name="goal_contribution_audit_entries", to=settings.AUTH_USER_MODEL)),
            ],
            options={"ordering": ["-created_at"]},
        ),
        migrations.AddIndex(model_name="goalcontributionaudit", index=models.Index(fields=["contribution", "created_at"], name="idx_goal_audit_goal_time")),
    ]
