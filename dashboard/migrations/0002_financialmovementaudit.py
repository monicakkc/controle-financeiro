import uuid

from django.conf import settings
from django.db import migrations, models
import django.db.models.deletion


class Migration(migrations.Migration):
    dependencies = [
        ("dashboard", "0001_initial"),
        migrations.swappable_dependency(settings.AUTH_USER_MODEL),
    ]

    operations = [
        migrations.CreateModel(
            name="FinancialMovementAudit",
            fields=[
                ("id", models.UUIDField(default=uuid.uuid4, editable=False, primary_key=True, serialize=False)),
                ("action", models.CharField(choices=[("created", "Criada"), ("updated", "Alterada"), ("cancelled", "Cancelada")], max_length=12)),
                ("before", models.JSONField(blank=True, null=True)),
                ("after", models.JSONField(blank=True, null=True)),
                ("created_at", models.DateTimeField(auto_now_add=True)),
                ("movement", models.ForeignKey(on_delete=django.db.models.deletion.CASCADE, related_name="audit_entries", to="dashboard.financialmovement")),
                ("user", models.ForeignKey(on_delete=django.db.models.deletion.CASCADE, related_name="movement_audit_entries", to=settings.AUTH_USER_MODEL)),
            ],
            options={"ordering": ["-created_at"]},
        ),
        migrations.AddIndex(
            model_name="financialmovementaudit",
            index=models.Index(fields=["movement", "created_at"], name="idx_audit_move_created"),
        ),
        migrations.AddIndex(
            model_name="financialmovementaudit",
            index=models.Index(fields=["user", "created_at"], name="idx_audit_user_created"),
        ),
    ]
