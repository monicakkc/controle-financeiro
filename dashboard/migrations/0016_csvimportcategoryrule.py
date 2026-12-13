import uuid

from django.conf import settings
from django.db import migrations, models
import django.db.models.deletion


class Migration(migrations.Migration):
    dependencies = [
        ("dashboard", "0015_debt_payoff_quote"),
        migrations.swappable_dependency(settings.AUTH_USER_MODEL),
    ]

    operations = [
        migrations.CreateModel(
            name="CsvImportCategoryRule",
            fields=[
                ("id", models.UUIDField(default=uuid.uuid4, editable=False, primary_key=True, serialize=False)),
                ("kind", models.CharField(choices=[("income", "Receita"), ("expense", "Despesa")], max_length=12)),
                ("description_key", models.CharField(max_length=240)),
                ("use_count", models.PositiveIntegerField(default=0)),
                ("last_used_at", models.DateTimeField(blank=True, null=True)),
                ("created_at", models.DateTimeField(auto_now_add=True)),
                ("updated_at", models.DateTimeField(auto_now=True)),
                ("category", models.ForeignKey(on_delete=django.db.models.deletion.PROTECT, related_name="csv_import_rules", to="dashboard.category")),
                ("user", models.ForeignKey(on_delete=django.db.models.deletion.CASCADE, related_name="csv_import_category_rules", to=settings.AUTH_USER_MODEL)),
            ],
            options={"ordering": ["kind", "description_key"]},
        ),
        migrations.AddConstraint(
            model_name="csvimportcategoryrule",
            constraint=models.UniqueConstraint(fields=("user", "kind", "description_key"), name="uq_csvcat_user_kind_desc"),
        ),
        migrations.AddIndex(
            model_name="csvimportcategoryrule",
            index=models.Index(fields=["user", "kind"], name="idx_csvcat_user_kind"),
        ),
    ]
